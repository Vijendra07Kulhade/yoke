"""One synchronous execution path for text and explicitly enabled tool turns."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
import time

from yoke.security.guardrails import Guardrails
from yoke.context.builder import ContextBuilder, ContextReport
from yoke.core.contracts import (
    FinishReason,
    Message,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ToolError,
    ToolDefinition,
    ToolResult,
    ToolCall,
)
from yoke.core.errors import AgentLoopError, ExecutionError, HarnessError, IterationLimitError
from yoke.observability.events import EventRecorder
from yoke.context.feedback import FeedbackBudget
from yoke.runtime.limits import RunBudget, validate_timeout
from yoke.tools.registry import ToolRegistry


class RunStatus(StrEnum):
    COMPLETED = "completed"
    TRUNCATED = "truncated"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class RunResult:
    status: RunStatus
    response: ModelResponse | None
    messages: tuple[Message, ...]
    tool_results: tuple[ToolResult, ...]
    iterations: int
    error: HarnessError | None = None
    tool_definitions: tuple[ToolDefinition, ...] = ()

    def __post_init__(self) -> None:
        if self.status is RunStatus.COMPLETED:
            if self.response is None or self.error is not None:
                raise ValueError("Completed runs require a response and no error.")
        elif self.error is None:
            raise ValueError("Incomplete runs require an operational error.")
        if self.status is RunStatus.TRUNCATED and (
            self.response is None or self.error_code != "output_truncated"
        ):
            raise ValueError("Truncated runs require partial output and output_truncated.")

    @property
    def error_code(self) -> str | None:
        return self.error.code if self.error else None

    @property
    def exit_status(self) -> int:
        return {
            RunStatus.COMPLETED: 0,
            RunStatus.TRUNCATED: 3,
            RunStatus.FAILED: 1,
            RunStatus.CANCELLED: 130,
        }[self.status]


class TurnRunner:
    def __init__(
        self,
        provider: ModelProvider,
        registry: ToolRegistry | None = None,
        *,
        max_iterations: int = 6,
        max_tool_calls: int = 8,
        context_builder: ContextBuilder | None = None,
        on_context: Callable[[ContextReport], None] | None = None,
        on_tool_result: Callable[[ToolResult], None] | None = None,
        trace: EventRecorder | None = None,
        run_timeout: float = 300,
        monotonic: Callable[[], float] = time.perf_counter,
        guard: Guardrails | None = None,
    ) -> None:
        if any(type(limit) is not int or limit < 1 for limit in (max_iterations, max_tool_calls)):
            raise ValueError(
                "Iteration and per-response tool-call limits must be positive integers."
            )
        self._guard = guard
        self._provider = provider
        self._registry = registry
        self._max_iterations = max_iterations
        self._max_tool_calls = max_tool_calls
        self._context_builder = context_builder if context_builder is not None else ContextBuilder()
        self._on_context = on_context
        self._on_tool_result = on_tool_result
        self._trace = trace
        validate_timeout(run_timeout)
        self._run_timeout = run_timeout
        self._clock = monotonic

    def run(self, request: ModelRequest, *, history: Sequence[Message] = ()) -> RunResult:
        if self._guard is not None:
            request = self._guard.messages(request, "input")
            if history:
                history = self._guard.messages(ModelRequest(history), "input").messages
        definitions = self._registry.definitions() if self._registry is not None else ()
        allowed_names = {definition.name for definition in definitions}
        if request.tools and tuple(request.tools) != definitions:
            raise ValueError("Request tools must match the registry definitions.")
        messages = list(request.messages)
        results: list[ToolResult] = []
        completed_calls: tuple[ToolCall, ...] = ()
        response = None
        model_calls = 0
        budget = RunBudget(self._run_timeout, monotonic=self._clock)
        turn = self._trace.turn_started() if self._trace is not None else None
        try:
            budget.check()
            builder = self._context_builder.for_turn(
                ModelRequest(messages, tools=definitions), context=budget
            )
            for iteration in range(1, self._max_iterations + 1):
                budget.check()
                context = builder.build(ModelRequest(messages, tools=definitions), history=history)
                if self._on_context is not None:
                    self._on_context(context.report)
                budget.check()
                model_calls += 1
                response = self._provider.complete(context.request, context=budget)
                budget.check()
                messages.append(
                    Message(
                        "assistant",
                        response.content,
                        tool_calls=response.tool_calls,
                        reasoning=response.reasoning,
                    )
                )
                error = self._classify(response)
                if error is not None:
                    raise error
                if not response.tool_calls:
                    result = RunResult(
                        RunStatus.COMPLETED, response, tuple(messages), tuple(results), model_calls
                    )
                    break
                if self._registry is None:
                    raise ExecutionError(
                        "Tool calls require the explicit agent command or tool mode.",
                        code="tool_calls_disabled",
                    )
                if len(response.tool_calls) > self._max_tool_calls:
                    raise AgentLoopError("Model requested too many tool calls; none were executed.")
                if iteration == self._max_iterations:
                    if self._trace is not None:
                        self._trace.iteration_limit(iteration)
                    raise IterationLimitError(
                        "Agent iteration limit reached without a final answer."
                    )
                feedback = FeedbackBudget.prepare(
                    builder,
                    ModelRequest(messages, tools=definitions),
                    response.tool_calls,
                    previous_calls=completed_calls,
                )
                for call in response.tool_calls:
                    budget.check()
                    if call.name in allowed_names:
                        outcome = self._registry.execute(
                            call.name, call.arguments, trace=self._trace, iteration=iteration
                        )
                    else:
                        observation = (
                            self._trace.tool_started("unregistered", iteration=iteration)
                            if self._trace is not None
                            else None
                        )
                        outcome = ToolResult(
                            call.name,
                            False,
                            error=ToolError(
                                "unknown_tool", "Tool was not advertised for this run."
                            ),
                        )
                        if self._trace is not None and observation is not None:
                            self._trace.tool_finished(
                                observation, success=False, error_code="unknown_tool"
                            )
                    results.append(outcome)
                    budget.check()
                    if self._on_tool_result is not None:
                        self._on_tool_result(outcome)
                messages = feedback.apply(messages, results)
                completed_calls += response.tool_calls
            else:
                raise AssertionError("The iteration loop must return or fail.")
        except HarnessError as exc:
            status = (
                RunStatus.TRUNCATED
                if exc.code == "output_truncated"
                else RunStatus.CANCELLED
                if exc.code == "cancelled"
                else RunStatus.FAILED
            )
            result = RunResult(status, response, tuple(messages), tuple(results), model_calls, exc)
        except KeyboardInterrupt:
            result = RunResult(
                RunStatus.CANCELLED,
                response,
                tuple(messages),
                tuple(results),
                model_calls,
                ExecutionError("Cancelled.", code="cancelled"),
            )
        except Exception as exc:
            if self._trace is not None and turn is not None:
                self._trace.turn_finished(turn, error=exc)
            raise
        if self._trace is not None and turn is not None:
            self._trace.turn_finished(turn, error=result.error)
        return replace(result, tool_definitions=definitions)

    @staticmethod
    def _classify(response: ModelResponse) -> HarnessError | None:
        if response.finish_reason == FinishReason.LENGTH:
            return ExecutionError(
                "Output was truncated; the turn was not saved.", code="output_truncated"
            )
        if response.finish_reason == FinishReason.OTHER or (
            response.finish_reason == FinishReason.TOOL_CALLS and not response.tool_calls
        ):
            return ExecutionError(
                "Provider reported an unsupported completion reason.",
                code="unsupported_finish_reason",
            )
        return None
