from concurrent.futures import ThreadPoolExecutor

import pytest

from agents.cma_agent.retrieval_cache import RetrievalCache, retrieval_cache, workflow_retrieval_cache


def test_cache_is_bounded_thread_safe_and_returns_detached_values():
    cache = RetrievalCache(max_bytes=4096, max_entries=8)

    def put(index):
        cache.put("context", (index,), ["evidence" * 20])

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(put, range(128)))

    stats = cache.stats()
    assert 0 < stats["entries"] <= 8
    assert stats["evictions"] > 0
    assert stats["peak_bytes"] <= 4096

    cache.put("rules", ("new",), [{"version": 2}])
    value = cache.get("rules", ("new",))
    value[0]["version"] = 3
    assert cache.get("rules", ("new",)) == [{"version": 2}]
    cache.put("context", ("oversized",), ["x" * 8192])
    assert cache.get("context", ("oversized",)) is None


def test_failed_workflow_clears_its_cache_and_next_workflow_starts_empty():
    with pytest.raises(RuntimeError):
        with workflow_retrieval_cache("first") as first:
            assert retrieval_cache.get() is first
            first.put("search", ("same query",), [])
            raise RuntimeError("mapping failed")
    assert retrieval_cache.get() is None
    assert first.stats()["entries"] == 0
    with workflow_retrieval_cache("second") as second:
        assert second.get("search", ("same query",)) is None
