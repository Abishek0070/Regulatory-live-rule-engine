"""Bounded storage for exact retrieval results within one CMA invocation."""

from collections import Counter, OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
from sys import getsizeof
from threading import Lock

from pydantic_core import to_json

from .timing import timings


retrieval_cache = ContextVar("cma_retrieval_cache", default=None)


class RetrievalCache:
    def __init__(self, *, max_bytes=2 * 1024 * 1024, max_entries=512):
        self._max_bytes = max_bytes
        self._max_entries = max_entries
        self._entries = OrderedDict()
        self._payload_bytes = 0
        self._peak_bytes = 0
        self._evictions = 0
        self._counts = Counter()
        self._lock = Lock()

    def get(self, category, key):
        encoded = to_json((category, key))
        with self._lock:
            data = self._entries.get(encoded)
            if data is not None:
                self._entries.move_to_end(encoded)
            label = f"{category} {'miss' if data is None else 'hit'}"
            self._counts[label] += 1
        sample = timings.get()
        if sample is not None:
            counts = sample.setdefault("retrieval cache", {})
            counts[label] = counts.get(label, 0) + 1
        return None if data is None else json.loads(data)

    def put(self, category, key, value):
        encoded = to_json((category, key))
        data = to_json(value)
        size = getsizeof(encoded) + getsizeof(data)
        if self._max_entries <= 0 or size + getsizeof(OrderedDict()) > self._max_bytes:
            return
        with self._lock:
            previous = self._entries.pop(encoded, None)
            if previous is not None:
                self._payload_bytes -= getsizeof(encoded) + getsizeof(previous)
            self._entries[encoded] = data
            self._payload_bytes += size
            while self._entries and (
                len(self._entries) > self._max_entries or self._size() > self._max_bytes
            ):
                old_key, old_data = self._entries.popitem(last=False)
                self._payload_bytes -= getsizeof(old_key) + getsizeof(old_data)
                self._evictions += 1
            self._peak_bytes = max(self._peak_bytes, self._size())

    def _size(self):
        return self._payload_bytes + getsizeof(self._entries)

    def stats(self):
        with self._lock:
            return {**self._counts, "entries": len(self._entries),
                    "peak_bytes": self._peak_bytes, "evictions": self._evictions}

    def clear(self):
        with self._lock:
            self._entries.clear()
            self._payload_bytes = 0


@contextmanager
def workflow_retrieval_cache(workflow_id):
    cache = RetrievalCache()
    token = retrieval_cache.set(cache)
    try:
        yield cache
    finally:
        retrieval_cache.reset(token)
        stats = cache.stats()
        cache.clear()
        logging.getLogger("uvicorn.error").info(
            "[CMA] Workflow %s retrieval cache %s", workflow_id, stats,
        )
