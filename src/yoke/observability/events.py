"""Allowlisted execution metadata, separate from conversation contents and usage."""

import math
import re
import time
from yoke.core.contracts import ExecutionContext

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Protocol, Self
from uuid import uuid4

from yoke.core.contracts import ModelProvider, ModelRequest, ModelResponse

_ID = re.compile(r"[0-9a-f]{32}\Z")
_TOOL = re.compile(r"[a-z][a-z0-9_]*\Z")
_EVENT_TYPES = frozenset(
    {
        "session_started",
        "session_finished",
        "session_failed",
        "model_call_started",
        "model_call_completed",
        "model_call_failed",
        "tool_requested",
        "policy_allowed",
        "policy_denied",
        "tool_completed",
        "tool_failed",
        "iteration_limit",
        "turn_started",
        "turn_finished",
        "turn_failed",
        "edit_proposed",
        "edit_approved",
        "edit_rejected",
        "edit_applied",
        "edit_failed",
        "route_selected",
        "route_denied",
        "route_failed",
    }
)
_ERROR_CODES = frozenset(
    {
        "model_error",
        "provider_unavailable",
        "request_timeout",
        "iteration_limit",
        "agent_limit",
        "context_budget",
        "session_error",
        "event_store_error",
        "invalid_configuration",
        "cancelled",
        "execution_failed",
        "policy_denied",
        "limit_exceeded",
        "unknown_tool",
        "invalid_arguments",
        "invalid_output",
        "tool_error",
        "output_truncated",
        "unsupported_finish_reason",
        "tool_calls_disabled",
        "output_too_large",
        "response_too_large",
        "run_deadline",
        "session_durability",
        "unsupported_capability",
        "gateway_auth",
        "guardrail_denied",
        "mcp_timeout",
        "mcp_unavailable",
        "mcp_response",
        "mcp_tool_error",
        "mcp_dependency",
        "task_not_found",
        "task_store_failed",
        "task_outcome_unknown",
        "task_backend_unavailable",
        "gateway_rate_limited",
        "gateway_http_error",
        "gateway_response",
        "gateway_unauthorized",
        "gateway_forbidden",
        "gateway_credentials",
        "edit_denied",
        "edit_conflict",
        "edit_failed",
        "edit_outcome_unknown",
        "route_unavailable",
    }
)


def safe_error_code(error: BaseException) -> str:
    if isinstance(error, KeyboardInterrupt):
        return "cancelled"
    if isinstance(error, ValueError):
        return "invalid_configuration"
    code = getattr(error, "code", "execution_failed")
    return code if isinstance(code, str) and code in _ERROR_CODES else "execution_failed"


def safe_tool_error_code(code: str | None) -> str:
    return code if isinstance(code, str) and code in _ERROR_CODES else "tool_error"


@dataclass(frozen=True)
class ExecutionEvent:
    trace_id: str
    session_id: str | None
    sequence: int
    timestamp: str
    event_type: str
    entry_point: str
    duration_ms: float = 0.0
    model_call_id: str | None = None
    tool_call_id: str | None = None
    tool_name: str | None = None
    iteration: int | None = None
    error_code: str | None = None
    model_calls: int = 0
    tool_calls: int = 0
    turn_id: str | None = None
    proposal_id: str | None = None
    route_name: str | None = None

    def __post_init__(self) -> None:
        for identifier in (
            self.trace_id,
            self.session_id,
            self.model_call_id,
            self.tool_call_id,
            self.turn_id,
            self.proposal_id,
        ):
            if identifier is not None and (
                not isinstance(identifier, str) or not _ID.fullmatch(identifier)
            ):
                raise ValueError("Invalid event identifier.")
        if not isinstance(self.trace_id, str) or not _ID.fullmatch(self.trace_id):
            raise ValueError("A trace ID is required.")
        if self.event_type not in _EVENT_TYPES or self.entry_point not in {
            "library",
            "ask",
            "agent",
            "start",
            "resume",
            "tools",
            "edit",
        }:
            raise ValueError("Invalid event type or entry point.")
        if (
            type(self.duration_ms) not in {int, float}
            or not math.isfinite(self.duration_ms)
            or self.duration_ms < 0
        ):
            raise ValueError("Event durations must be finite and nonnegative.")
        if self.error_code is not None and self.error_code not in _ERROR_CODES:
            raise ValueError("Invalid event error code.")
        if self.route_name is not None and self.route_name not in {"local", "enterprise"}:
            raise ValueError("Invalid routing event name.")
        if self.tool_name is not None and (
            not isinstance(self.tool_name, str) or not _TOOL.fullmatch(self.tool_name)
        ):
            raise ValueError("Invalid event tool name.")
        for value, minimum in ((self.sequence, 1), (self.model_calls, 0), (self.tool_calls, 0)):
            if type(value) is not int or value < minimum:
                raise ValueError("Invalid event counter.")
        if self.iteration is not None and (type(self.iteration) is not int or self.iteration < 1):
            raise ValueError("Invalid event iteration.")
        timestamp = datetime.fromisoformat(self.timestamp)
        offset = timestamp.utcoffset()
        if offset is None or offset.total_seconds() != 0:
            raise ValueError("Event timestamps must use UTC.")

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class EventSink(Protocol):
    def append(self, event: ExecutionEvent) -> None: ...


class MemoryEventSink:
    def __init__(self) -> None:
        self._events: list[ExecutionEvent] = []

    def append(self, event: ExecutionEvent) -> None:
        self._events.append(event)

    @property
    def events(self) -> tuple[ExecutionEvent, ...]:
        return tuple(self._events)


@dataclass(frozen=True)
class _Call:
    identifier: str
    started: float
    iteration: int | None
    tool_name: str | None = None


class EventRecorder:
    """One synchronous invocation. Resume uses a new trace ID and the same session ID."""

    def __init__(
        self,
        sink: EventSink,
        *,
        session_id: str | None = None,
        entry_point: str = "library",
        monotonic: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.trace_id = uuid4().hex
        self.session_id = session_id
        self.entry_point = entry_point
        self._sink = sink
        self._clock = monotonic
        self._sequence = 0
        self._model_calls = 0
        self._tool_calls = 0
        self._turn_id: str | None = None
        self._sink_error: Exception | None = None
        self._failure: BaseException | None = None

    def _emit(
        self,
        event_type: str,
        *,
        started: float | None = None,
        model: _Call | None = None,
        tool: _Call | None = None,
        iteration: int | None = None,
        error_code: str | None = None,
        proposal_id: str | None = None,
        route_name: str | None = None,
    ) -> None:
        duration = 0.0 if started is None else max(0.0, (self._clock() - started) * 1000)
        self._sequence += 1
        if self._sink_error is not None:
            raise self._sink_error
        try:
            self._sink.append(
                ExecutionEvent(
                    self.trace_id,
                    self.session_id,
                    self._sequence,
                    datetime.now(UTC).isoformat(),
                    event_type,
                    self.entry_point,
                    duration,
                    model_call_id=model.identifier if model else None,
                    tool_call_id=tool.identifier if tool else None,
                    tool_name=tool.tool_name if tool else None,
                    iteration=iteration
                    if iteration is not None
                    else (tool.iteration if tool else None),
                    error_code=error_code,
                    model_calls=self._model_calls,
                    tool_calls=self._tool_calls,
                    turn_id=self._turn_id,
                    proposal_id=proposal_id,
                    route_name=route_name,
                )
            )
        except Exception as exc:
            self._sink_error = exc
            raise

    def __enter__(self) -> Self:
        self._started = self._clock()
        self._emit("session_started")
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if self._sink_error is not None:
            return
        failure = exc if exc is not None else self._failure
        self._emit(
            "session_finished" if failure is None else "session_failed",
            started=self._started,
            error_code=None if failure is None else safe_error_code(failure),
        )

    def record_failure(self, error: BaseException) -> None:
        """Mark an invocation failed when a caller handles its terminal result."""
        self._failure = error

    def edit_event(
        self, event_type: str, proposal_id: str, *, error_code: str | None = None
    ) -> None:
        if event_type not in {
            "edit_proposed",
            "edit_approved",
            "edit_rejected",
            "edit_applied",
            "edit_failed",
        }:
            raise ValueError("Invalid edit event.")
        self._emit(event_type, proposal_id=proposal_id, error_code=error_code)

    def routing_decided(
        self, route_name: str, *, error: BaseException | None = None, failed: bool = False
    ) -> None:
        self._emit(
            "route_failed" if failed else ("route_denied" if error else "route_selected"),
            route_name=route_name,
            error_code=safe_error_code(error) if error else None,
        )

    def turn_started(self) -> _Call:
        call = _Call(uuid4().hex, self._clock(), None)
        self._turn_id = call.identifier
        self._emit("turn_started")
        return call

    def turn_finished(self, call: _Call, *, error: BaseException | None = None) -> None:
        if self._sink_error is not None:
            self._turn_id = None
            return
        self._emit(
            "turn_finished" if error is None else "turn_failed",
            started=call.started,
            error_code=None if error is None else safe_error_code(error),
        )
        self._turn_id = None

    def model_started(self) -> _Call:
        self._model_calls += 1
        call = _Call(uuid4().hex, self._clock(), None)
        self._emit("model_call_started", model=call)
        return call

    def model_finished(self, call: _Call, error: BaseException | None = None) -> None:
        self._emit(
            "model_call_completed" if error is None else "model_call_failed",
            model=call,
            started=call.started,
            error_code=None if error is None else safe_error_code(error),
        )

    def tool_started(self, name: str, *, iteration: int | None = None) -> _Call:
        self._tool_calls += 1
        call = _Call(uuid4().hex, self._clock(), iteration, name)
        self._emit("tool_requested", tool=call)
        return call

    def policy_decided(self, call: _Call, *, allowed: bool) -> None:
        self._emit(
            "policy_allowed" if allowed else "policy_denied",
            tool=call,
            started=call.started,
            error_code=None if allowed else "policy_denied",
        )

    def tool_finished(self, call: _Call, *, success: bool, error_code: str | None = None) -> None:
        code = safe_tool_error_code(error_code)
        self._emit(
            "tool_completed" if success else "tool_failed",
            tool=call,
            started=call.started,
            error_code=None if success else code,
        )

    def iteration_limit(self, iteration: int) -> None:
        self._emit("iteration_limit", iteration=iteration, error_code="iteration_limit")


class ObservedProvider:
    """Measure the shared complete boundary without inspecting request/response contents."""

    def __init__(self, provider: ModelProvider, trace: EventRecorder) -> None:
        self._provider, self._trace = provider, trace

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        call = self._trace.model_started()
        try:
            response = (
                self._provider.complete(request)
                if context is None
                else self._provider.complete(request, context=context)
            )
        except (Exception, KeyboardInterrupt) as exc:
            self._trace.model_finished(call, exc)
            raise
        self._trace.model_finished(call)
        return response
