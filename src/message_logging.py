"""Request-scoped message diagnostics. Never pass payloads or exception text here."""

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter
from uuid import uuid4

logger = logging.getLogger("bookworm.messages")
logger.setLevel(logging.INFO)
if not logger.hasHandlers():
    logger.addHandler(logging.StreamHandler())


SAFE_FIELDS = frozenset({
    "status_code", "duration_ms", "failed_stage", "error_type", "provider",
    "persistence", "stage", "scope", "input_count", "result_count", "resource_access",
})


def elapsed(start):
    return round((perf_counter() - start) * 1000, 3)


@dataclass
class RequestTrace:
    request_id: str = field(default_factory=lambda: str(uuid4()))
    started: float = field(default_factory=perf_counter)
    book_id: int | None = None
    persistence: str = "skipped"
    resource_access: str | None = None
    failed_stage: str | None = None
    error_type: str | None = None
    provider: str | None = None

    def emit(self, event, level=logging.INFO, **fields):
        record = {"event": event, "request_id": self.request_id, "book_id": self.book_id}
        if fields.get("stage") == "rag_init" and self.resource_access is not None:
            fields["resource_access"] = self.resource_access
        record.update((key, value) for key, value in fields.items() if key in SAFE_FIELDS)
        logger.log(level, json.dumps(record))

    def finish(self, status):
        if status == 422:
            self.failed_stage = "validation"
            self.error_type = "RequestValidationError"
        self.emit(
            "request_finished", logging.ERROR if status >= 500 else logging.INFO,
            status_code=status, duration_ms=elapsed(self.started),
            failed_stage=self.failed_stage, error_type=self.error_type,
            provider=self.provider, persistence=self.persistence,
        )


# Starlette runs handlers in child tasks. Share the trace object within one request.
current_trace: ContextVar[RequestTrace | None] = ContextVar("message_trace", default=None)


@contextmanager
def trace_request():
    trace = RequestTrace()
    token = current_trace.set(trace)
    try:
        yield trace
    finally:
        current_trace.reset(token)


@dataclass
class Counts:
    input_count: int | None = None
    result_count: int | None = None


@contextmanager
def stage(name, *, scope=None, provider=None):
    trace = current_trace.get()
    counts = Counts()
    start = perf_counter()
    error = None
    try:
        yield counts
    except BaseException as exc:
        error = type(exc).__name__
        if trace and name != "search_attempt":
            trace.failed_stage = name
            trace.error_type = error
            trace.provider = provider
        raise
    finally:
        if trace:
            trace.emit(
                "stage_finished", stage=name, duration_ms=elapsed(start),
                scope=scope, provider=provider, input_count=counts.input_count,
                result_count=counts.result_count, error_type=error,
            )
