from contextlib import contextmanager
from contextvars import ContextVar
import logging
from time import perf_counter_ns

timings = ContextVar("cma_timings", default=None)
LABELS = ("Embedding", "DB connection", "Hybrid retrieval",
          "Clause retrieval", "Context retrieval", "Rule retrieval", "LLM analysis", "Checkpoint write")


@contextmanager
def measure(label, sample=None):
    sample = timings.get() if sample is None else sample
    if sample is None:
        yield
        return
    started = perf_counter_ns()
    try:
        yield
    finally:
        sample[label] = sample.get(label, 0) + perf_counter_ns() - started


def log_obligation(identifier, sample, outcome):
    lines = [f"[CMA] Obligation: {identifier} ({outcome})"]
    for label in LABELS:
        if label in sample:
            value = f"{sample[label] / 1_000_000:.1f} ms"
        elif sample.get("retrieval cached") and label not in {"LLM analysis", "Checkpoint write"} or sample.get("mapping cached") and label in {"LLM analysis", "Checkpoint write"}:
            value = "cached"
        else:
            value = "not run"
        lines.append(f"{label + ':':<20}{value}")
    lines.append(f"{'SQL queries:':<20}{sample.get('SQL queries', 0)}")
    if sample.get("retrieval cache"):
        counts = ", ".join(f"{key}={value}" for key, value in sample["retrieval cache"].items())
        lines.append(f"Retrieval cache:    {counts}")
    total = sample.get("retrieval total", 0) + sample.get("analysis total", 0)
    lines.append(f"{'Total:':<20}{total / 1_000_000:.1f} ms")
    logging.getLogger("uvicorn.error").info("\n".join(lines))
