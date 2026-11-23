"""Validated dispatch to explicitly registered trusted Python callables."""

import json
from collections.abc import Callable
from typing import TYPE_CHECKING

from yoke.core.contracts import ToolDefinition as ToolDefinition
from yoke.core.contracts import ToolError as ToolError
from yoke.core.contracts import ToolParameter as ToolParameter
from yoke.core.contracts import ToolResult as ToolResult
from yoke.security.guardrails import GuardrailDenied
from yoke.security.policy import PolicyDenied, ToolPolicy

if TYPE_CHECKING:
    from yoke.observability.events import EventRecorder


class ToolInputError(ValueError):
    """A tool may raise this with a safe explanation of invalid input."""


class ToolCallError(Exception):
    """Lookup or schema validation failed before a callable was invoked."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ToolRegistry:
    """Dispatch only explicitly registered code; this is not a Python sandbox.

    Schemas support strings and bounded integers, explicit defaults, and no extra fields.
    Only developer-controlled callables may be registered. Results are untrusted
    JSON data; nothing in their text is interpreted as instructions or code.
    """

    def __init__(self, *, policy: ToolPolicy | None = None) -> None:
        self._tools: dict[str, tuple[ToolDefinition, Callable[..., object]]] = {}
        self._policy = ToolPolicy() if policy is None else policy

    def register(self, definition: ToolDefinition, implementation: Callable[..., object]) -> None:
        if definition.name in self._tools:
            raise ValueError(f"Tool {definition.name} is already registered.")
        if not callable(implementation):
            raise TypeError("Tool implementation must be callable.")
        self._tools[definition.name] = (definition, implementation)

    def schemas(self) -> list[dict[str, object]]:
        return [definition.schema() for definition in self.definitions()]

    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(self._tools[name][0] for name in sorted(self._tools))

    def lookup(self, name: str) -> ToolDefinition:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolCallError("unknown_tool", "Tool is not registered.")
        return self._tools[name][0]

    def check_replay(self, definition: ToolDefinition) -> None:
        if self.lookup(definition.name) != definition:
            raise ToolCallError(
                "invalid_arguments", "Saved tool definition differs from the current registry."
            )
        self._policy.authorize_tool(definition.name, definition.access)

    def validate(self, name: str, arguments: object) -> dict[str, str | int]:
        definition = self.lookup(name)
        expected = {parameter.name for parameter in definition.parameters}
        required = {parameter.name for parameter in definition.parameters if parameter.required}
        if (
            not isinstance(arguments, dict)
            or not required.issubset(arguments)
            or not set(arguments).issubset(expected)
        ):
            raise ToolCallError(
                "invalid_arguments",
                "Arguments must be an object with required fields: "
                + (", ".join(sorted(required)) or "none")
                + "; allowed fields: "
                + (", ".join(sorted(expected)) or "none")
                + ".",
            )
        validated: dict[str, str | int] = {}
        for parameter in definition.parameters:
            value = arguments.get(parameter.name, parameter.default)
            if not parameter.accepts(value):
                raise ToolCallError(
                    "invalid_arguments", "Arguments do not match the registered schema."
                )
            assert isinstance(value, (str, int))
            validated[parameter.name] = value
        return validated

    def execute(
        self,
        name: str,
        arguments: object,
        *,
        trace: "EventRecorder | None" = None,
        iteration: int | None = None,
    ) -> ToolResult:
        if trace is None:
            return self._inspect_result(self._execute(name, arguments))
        # Never record unknown model-controlled names or model-provided call IDs.
        label = name if isinstance(name, str) and name in self._tools else "unregistered"
        call = trace.tool_started(label, iteration=iteration)
        try:
            result = self._execute(
                name,
                arguments,
                on_policy=lambda allowed: trace.policy_decided(call, allowed=allowed),
            )
            result = self._inspect_result(result)
        except GuardrailDenied:
            trace.tool_finished(call, success=False, error_code="guardrail_denied")
            raise
        except KeyboardInterrupt:
            trace.tool_finished(call, success=False, error_code="cancelled")
            raise
        trace.tool_finished(
            call, success=result.success, error_code=result.error.code if result.error else None
        )
        return result

    def _inspect_result(self, result: ToolResult) -> ToolResult:
        if self._policy.guard is None:
            return result
        if result.error is not None:
            message = self._policy.guard.inspect(result.error.message, "tool_result")
            assert isinstance(message, str)
            return ToolResult(result.tool, False, error=ToolError(result.error.code, message))
        return ToolResult(
            result.tool, True, data=self._policy.guard.inspect(result.data, "tool_result")
        )

    def _execute(
        self, name: str, arguments: object, *, on_policy: Callable[[bool], None] | None = None
    ) -> ToolResult:
        result_name = name if isinstance(name, str) and name.strip() else "unregistered"
        try:
            validated = self.validate(name, arguments)
            self._policy.authorize(name, self.lookup(name).access, validated)
            if on_policy is not None:
                on_policy(True)
            data = _invoke(self._tools[name][1], validated)
        except PolicyDenied as exc:
            if on_policy is not None:
                on_policy(False)
            return ToolResult(name, False, error=ToolError(exc.code, str(exc)))
        except ToolCallError as exc:
            return ToolResult(result_name, False, error=ToolError(exc.code, str(exc)))
        except ToolInputError as exc:
            return ToolResult(name, False, error=ToolError("invalid_arguments", str(exc)))
        try:
            json.dumps(data, allow_nan=False)
        except (ValueError, TypeError, OverflowError, RecursionError):
            return ToolResult(
                name, False, error=ToolError("invalid_output", "Tool returned non-JSON data.")
            )
        return ToolResult(name, True, data=data)


def _invoke(implementation: Callable[..., object], arguments: dict[str, str | int]) -> object:
    """Translate implementation failures into safe registry errors at the call boundary."""
    try:
        return implementation(**arguments)
    except (ToolInputError, PolicyDenied, ToolCallError):
        raise
    except Exception as exc:
        # Preserve the cause for debugging without putting it in the tool result.
        raise ToolCallError("execution_failed", "Tool execution failed.") from exc
