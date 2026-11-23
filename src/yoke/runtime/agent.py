"""Compatibility adapter for callers expecting exceptions from AgentLoop."""

from collections.abc import Callable
from dataclasses import dataclass

from yoke.context.builder import ContextBuilder, ContextReport
from yoke.core.contracts import Message, ModelProvider, ModelRequest, ModelResponse, ToolResult
from yoke.core.errors import AgentLoopError as AgentLoopError
from yoke.core.errors import IterationLimitError as IterationLimitError
from yoke.observability.events import EventRecorder
from yoke.runtime.runner import TurnRunner
from yoke.tools.registry import ToolRegistry


@dataclass(frozen=True)
class AgentResult:
    response: ModelResponse
    messages: tuple[Message, ...]
    tool_results: tuple[ToolResult, ...]
    iterations: int


class AgentLoop:
    def __init__(
        self,
        provider: ModelProvider,
        registry: ToolRegistry,
        *,
        max_iterations: int = 6,
        max_tool_calls: int = 8,
        on_tool_result: Callable[[ToolResult], None] | None = None,
        context_builder: ContextBuilder | None = None,
        on_context: Callable[[ContextReport], None] | None = None,
        trace: EventRecorder | None = None,
    ) -> None:
        self._runner = TurnRunner(
            provider,
            registry,
            max_iterations=max_iterations,
            max_tool_calls=max_tool_calls,
            on_tool_result=on_tool_result,
            context_builder=context_builder,
            on_context=on_context,
            trace=trace,
        )

    def run(self, request: ModelRequest) -> AgentResult:
        result = self._runner.run(request)
        if result.error is not None:
            if result.error.code == "cancelled":
                raise KeyboardInterrupt
            raise result.error
        assert result.response is not None
        return AgentResult(result.response, result.messages, result.tool_results, result.iterations)
