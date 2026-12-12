"""Explicit correlation propagation, including background and worker threads."""

from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

from .audit import encode
from .logger import safe_id, safe_service, write

_correlation = ContextVar("prism_correlation_id", default=None)


def trace_id(workflow_id, candidate=None):
    return safe_id(candidate) or safe_id(_correlation.get()) or safe_id(workflow_id)


@contextmanager
def bind_trace(workflow_id, correlation_id=None):
    token = _correlation.set(trace_id(workflow_id, correlation_id))
    try:
        yield _correlation.get()
    finally:
        _correlation.reset(token)


def record(service, event, workflow_id, *, correlation_id=None, task_id=None,
           status="pending", duration_ms=None, error=None, evidence_refs=(), metadata=None):
    """The existing SQLite events table remains the sole audit store."""
    key = safe_id(workflow_id)
    if key is None:
        return
    correlation = trace_id(key, correlation_id)
    service = safe_service(service)
    log = write("ERROR" if status == "failed" else "WARNING" if status == "retry" else "INFO",
                service, event, workflow_id=key, correlation_id=correlation, task_id=task_id,
                status=status, duration_ms=duration_ms, error=error, metadata=metadata)
    try:
        from workflow_events import emit
        emit(service, event, encode(correlation_id=correlation, status=status,
                                   task_id=task_id, duration_ms=duration_ms,
                                   error=error, evidence_refs=evidence_refs, log=log,
                                   metadata=metadata), key=key)
    except Exception:
        pass


@contextmanager
def span(service, event, workflow_id, *, correlation_id=None, task_id=None):
    started = monotonic()
    try:
        yield
    except Exception as exc:
        record(service, event, workflow_id, correlation_id=correlation_id,
               task_id=task_id, status="failed", duration_ms=(monotonic()-started)*1000,
               error=exc)
        raise
    else:
        record(service, event, workflow_id, correlation_id=correlation_id,
               task_id=task_id, status="success", duration_ms=(monotonic()-started)*1000)
