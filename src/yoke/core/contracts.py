"""Validated provider-neutral records; independent of execution implementations."""

import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Literal, Protocol

_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")


@dataclass(frozen=True)
class ToolParameter:
    """The supported schema subset: strings and bounded integers, with defaults."""

    name: str
    description: str
    kind: Literal["string", "integer"] = "string"
    required: bool = True
    default: str | int | None = None
    minimum: int | None = None
    maximum: int | None = None

    def __post_init__(self) -> None:
        _validate_name_and_description(self.name, self.description)
        if self.kind not in {"string", "integer"} or type(self.required) is not bool:
            raise ValueError("Invalid parameter type or required flag.")
        for bound in (self.minimum, self.maximum):
            if bound is not None and (self.kind != "integer" or type(bound) is not int):
                raise ValueError("Only integer parameters support integer bounds.")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Parameter bounds are reversed.")
        if not self.required and not self.accepts(self.default):
            raise ValueError("Optional parameters require a valid default.")
        if self.required and self.default is not None:
            raise ValueError("Required parameters cannot specify a default.")

    def accepts(self, value: object) -> bool:
        if self.kind == "string":
            return isinstance(value, str)
        return (
            type(value) is int
            and (self.minimum is None or value >= self.minimum)
            and (self.maximum is None or value <= self.maximum)
        )

    def schema(self) -> dict[str, object]:
        schema: dict[str, object] = {"type": self.kind, "description": self.description}
        if not self.required:
            schema["default"] = self.default
        if self.minimum is not None:
            schema["minimum"] = self.minimum
        if self.maximum is not None:
            schema["maximum"] = self.maximum
        return schema


@dataclass(frozen=True)
class ToolDefinition:
    """Model-facing metadata, separate from the Python implementation."""

    name: str
    description: str
    parameters: tuple[ToolParameter, ...] = ()
    access: Literal["compute", "read", "list"] = "compute"

    def __post_init__(self) -> None:
        _validate_name_and_description(self.name, self.description)
        if self.access not in {"compute", "read", "list"}:
            raise ValueError("Tool access must be compute, read, or list.")
        parameters = tuple(self.parameters)
        if any(not isinstance(parameter, ToolParameter) for parameter in parameters):
            raise ValueError("Tool parameters must be ToolParameter objects.")
        if len({parameter.name for parameter in parameters}) != len(parameters):
            raise ValueError("Tool parameter names must be unique.")
        object.__setattr__(self, "parameters", parameters)

    def schema(self) -> dict[str, object]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": {parameter.name: parameter.schema() for parameter in self.parameters},
                "required": [parameter.name for parameter in self.parameters if parameter.required],
                "additionalProperties": False,
            },
        }


@dataclass(frozen=True)
class ToolError:
    code: str
    message: str

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code or not isinstance(self.message, str):
            raise ValueError("Tool errors require a code and safe message.")


@dataclass(frozen=True)
class ToolResult:
    tool: str
    success: bool
    data: object = None
    error: ToolError | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.tool, str)
            or not self.tool.strip()
            or type(self.success) is not bool
        ):
            raise ValueError("Tool outcomes require a name and boolean success flag.")
        if self.success and self.error is not None:
            raise ValueError("Successful tool outcomes cannot contain an error.")
        if not self.success and (not isinstance(self.error, ToolError) or self.data is not None):
            raise ValueError("Failed tool outcomes require an error and no data.")
        json.dumps(self.data, allow_nan=False)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ToolCall:
    """Structured model request for a tool; arguments still require registry validation."""

    name: str
    arguments: object
    call_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Tool call name must be nonempty text.")
        if self.call_id is not None and (not isinstance(self.call_id, str) or not self.call_id):
            raise ValueError("Tool call ID must be nonempty text when provided.")
        try:
            json.dumps(self.arguments, allow_nan=False)
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            raise ValueError("Tool call arguments must be JSON data.") from exc


@dataclass(frozen=True)
class Message:
    """One text message; user/system text is nonempty, assistant text may be empty."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_name: str | None = None
    tool_call_id: str | None = None
    reasoning: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.role not in ("system", "user", "assistant", "tool"):
            raise ValueError("Message role must be system, user, assistant, or tool.")
        if not isinstance(self.content, str) or (
            self.role != "assistant" and not self.content.strip()
        ):
            raise ValueError("Message content (prompt) must be nonempty text.")
        calls = tuple(self.tool_calls)
        if any(not isinstance(call, ToolCall) for call in calls) or (
            calls and self.role != "assistant"
        ):
            raise ValueError("Only assistant messages may contain structured tool calls.")
        if self.role == "tool":
            if not isinstance(self.tool_name, str) or not self.tool_name.strip():
                raise ValueError("Tool messages require a tool name.")
        elif self.tool_name is not None or self.tool_call_id is not None:
            raise ValueError("Only tool messages may identify a tool result.")
        if self.tool_call_id is not None and (
            not isinstance(self.tool_call_id, str) or not self.tool_call_id
        ):
            raise ValueError("Tool result call ID must be nonempty text when provided.")
        if self.reasoning is not None and (
            self.role != "assistant" or not isinstance(self.reasoning, str)
        ):
            raise ValueError("Only assistant messages may carry textual continuation metadata.")
        object.__setattr__(self, "tool_calls", calls)


@dataclass(frozen=True)
class ModelRequest:
    """An immutable snapshot of ordered messages for one synchronous model call."""

    messages: Sequence[Message]
    tools: Sequence[ToolDefinition] = ()

    def __post_init__(self) -> None:
        try:
            messages = tuple(self.messages)
        except TypeError as exc:
            raise ValueError(
                "ModelRequest requires a nonempty sequence of Message objects."
            ) from exc
        if not messages or any(not isinstance(message, Message) for message in messages):
            raise ValueError("ModelRequest requires a nonempty sequence of Message objects.")
        object.__setattr__(self, "messages", messages)
        tools = tuple(self.tools)
        if any(not isinstance(tool, ToolDefinition) for tool in tools):
            raise ValueError("Request tools must be ToolDefinition objects.")
        if len({tool.name for tool in tools}) != len(tools):
            raise ValueError("Request tool names must be unique.")
        object.__setattr__(self, "tools", tools)

    @classmethod
    def from_prompt(cls, prompt: str, *, tools: Sequence[ToolDefinition] = ()) -> "ModelRequest":
        return cls((Message("user", prompt),), tools=tools)

    @property
    def normalized_characters(self) -> int:
        """Shared context/routing bound, independent of provider wire/token encoding."""
        return len(
            json.dumps(
                {
                    "messages": [asdict(message) for message in self.messages],
                    "tools": [tool.schema() for tool in self.tools],
                },
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )


class FinishReason(StrEnum):
    """Shared completion categories; adapters map provider-specific reasons."""

    STOP = "stop"
    LENGTH = "length"
    OTHER = "other"
    TOOL_CALLS = "tool_calls"


class ResponseSource(StrEnum):
    """Whether this call reached a provider or replayed a harness-cached answer."""

    MODEL = "model"
    CACHE = "cache"


@dataclass(frozen=True)
class TokenUsage:
    """Reported counts; cached input is a subset of input, never an additional token total.

    None means unreported, while zero is a real count. These are token counts,
    not billing rates; provider-side caching does not imply zero usage or cost.
    """

    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None

    def __post_init__(self) -> None:
        for value in (self.input_tokens, self.output_tokens, self.cached_input_tokens):
            if value is not None and (
                not isinstance(value, int) or isinstance(value, bool) or value < 0
            ):
                raise ValueError("Token counts must be nonnegative integers or None.")
        if (
            self.input_tokens is not None
            and self.cached_input_tokens is not None
            and self.cached_input_tokens > self.input_tokens
        ):
            raise ValueError("Cached input tokens cannot exceed total input tokens.")


@dataclass(frozen=True)
class ModelResponse:
    """One normalized text completion, independent of a provider's wire format.

    model identifies the returned model (or requested model when unreported).
    provider identifies the adapter. Missing finish reason or usage is None.
    response_source distinguishes a provider call from a harness-cache replay.
    Provider prompt caching still has response_source=MODEL.
    No raw provider payload is required to consume this response.
    """

    content: str
    model: str
    provider: str
    finish_reason: FinishReason | None = None
    usage: TokenUsage | None = None
    response_source: ResponseSource = ResponseSource.MODEL
    tool_calls: tuple[ToolCall, ...] = ()
    reasoning: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.content, str) or any(
            not isinstance(value, str) or not value.strip() for value in (self.model, self.provider)
        ):
            raise ValueError(
                "Model responses require textual content, model, and provider identifiers."
            )
        if self.finish_reason is not None and not isinstance(self.finish_reason, FinishReason):
            raise ValueError("Finish reason must use the normalized FinishReason contract.")
        if self.usage is not None and not isinstance(self.usage, TokenUsage):
            raise ValueError("Usage must be normalized TokenUsage when reported.")
        if not isinstance(self.response_source, ResponseSource):
            raise ValueError(
                "Response source must identify model execution or explicit cache replay."
            )
        if self.reasoning is not None and not isinstance(self.reasoning, str):
            raise ValueError("Continuation metadata must be text when provided.")
        calls = tuple(self.tool_calls)
        if any(not isinstance(call, ToolCall) for call in calls):
            raise ValueError("Response tool calls must be ToolCall objects.")
        object.__setattr__(self, "tool_calls", calls)


class ExecutionContext(Protocol):
    """A cooperative operation budget; implementations raise safe operational errors."""

    def check(self) -> None: ...

    def remaining(self) -> float: ...


class ModelProvider(Protocol):
    """Own response normalization through provider-specific implementations.

    Implementations validate provider payloads and produce the shared ModelResponse.
    The cache provenance and usage layer consumes that normalized response; it does
    not interpret provider payloads or redo normalization.
    """

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        """Return a normalized response, or raise ModelError on a provider failure.

        Adapters validate external payloads and normalize fields before returning.
        ModelRequest validates messages before a provider is invoked. Blank user
        or system text raises ValueError; saved assistant text may be empty.
        Calls are synchronous and non-streaming.
        """
        ...


def _validate_name_and_description(name: str, description: str) -> None:
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(
            "Tool and parameter names must use lowercase letters, digits, and underscores."
        )
    if not isinstance(description, str) or not description.strip():
        raise ValueError("Tool and parameter descriptions must not be empty.")
