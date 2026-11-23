"""Replay active history and save only completed turns."""

from collections.abc import Callable
from dataclasses import replace

from yoke.security.guardrails import Guardrails
from yoke.context.builder import ContextBuilder, ContextReport
from yoke.core.contracts import ModelProvider, ModelRequest
from yoke.runtime.runner import RunResult, RunStatus, TurnRunner
from yoke.observability.events import EventRecorder
from yoke.storage.sessions import Session, SessionStore
from yoke.storage.sessions import SessionError
from yoke.tools.registry import ToolRegistry, ToolCallError
from yoke.core.contracts import ToolResult
from yoke.security.policy import PolicyDenied
from yoke.core.transcript import CompletedTurn


def validate_replay(session: Session, registry: ToolRegistry | None) -> None:
    if any(message.tool_calls for message in session.messages) and registry is None:
        raise SessionError("Saved tool exchanges require explicit --tools mode.")
    if registry is not None:
        try:
            for turn in session.turns:
                for definition in turn.tool_definitions:
                    registry.check_replay(definition)
        except (ToolCallError, PolicyDenied) as exc:
            raise SessionError(
                "Saved tool definitions are unavailable or incompatible with current policy."
            ) from exc


class Conversation:
    def __init__(
        self,
        session: Session,
        provider: ModelProvider,
        store: SessionStore,
        *,
        context_builder: ContextBuilder | None = None,
        on_context: Callable[[ContextReport], None] | None = None,
        trace: EventRecorder | None = None,
        run_timeout: float = 300,
        registry: ToolRegistry | None = None,
        max_iterations: int = 6,
        max_tool_calls: int = 8,
        on_tool_result: Callable[[ToolResult], None] | None = None,
        guard: Guardrails | None = None,
    ) -> None:
        self.session = session
        self._store = store
        self._registry = registry
        validate_replay(session, registry)
        self._runner = TurnRunner(
            provider,
            registry,
            guard=guard,
            context_builder=context_builder,
            on_context=on_context,
            trace=trace,
            run_timeout=run_timeout,
            max_iterations=max_iterations,
            max_tool_calls=max_tool_calls,
            on_tool_result=on_tool_result,
        )

    def send(self, text: str) -> RunResult:
        validate_replay(self.session, self._registry)
        result = self._runner.run(ModelRequest.from_prompt(text), history=self.session.messages)
        if result.status is not RunStatus.COMPLETED:
            return result
        assert result.response is not None
        used = {call.name for message in result.messages for call in message.tool_calls}
        turn = CompletedTurn(
            tuple(replace(message, reasoning=None) for message in result.messages),
            result.response.finish_reason,
            tuple(definition for definition in result.tool_definitions if definition.name in used),
            result.tool_results,
        )
        updated = self.session.append(turn)
        self._store.save(updated)
        self.session = updated
        return result
