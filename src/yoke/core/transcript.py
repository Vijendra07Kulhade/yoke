"""Completed transcript validation, independent of context assembly and storage."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
import json

from yoke.core.contracts import (
    FinishReason,
    Message,
    ToolCall,
    ToolDefinition,
    ToolError,
    ToolParameter,
    ToolResult,
)
from yoke.core.errors import ContextError


def split_turns(messages: Sequence[Message], *, complete: bool) -> list[tuple[Message, ...]]:
    """Validate user/assistant turns, including ordered tool-call/result batches."""
    turns: list[tuple[Message, ...]] = []
    index = 0
    while index < len(messages):
        start = index
        if messages[index].role != "user":
            raise ContextError("A conversational turn must begin with a user message.")
        index += 1
        while True:
            if index == len(messages):
                if complete:
                    raise ContextError("Saved history contains an incomplete turn.")
                return turns
            assistant = messages[index]
            if assistant.role != "assistant":
                raise ContextError("Expected an assistant after a user or tool-result batch.")
            index += 1
            if not assistant.tool_calls:
                turns.append(tuple(messages[start:index]))
                break
            for call in assistant.tool_calls:
                if index == len(messages):
                    raise ContextError("A tool-call batch is missing a result.")
                result = messages[index]
                if (
                    result.role != "tool"
                    or result.tool_name != call.name
                    or result.tool_call_id != call.call_id
                ):
                    raise ContextError("Tool results must match their calls in order.")
                index += 1
    if not complete:
        raise ContextError("Current input must end with a user or complete tool-result batch.")
    return turns


@dataclass(frozen=True)
class CompletedTurn:
    messages: tuple[Message, ...]
    finish_reason: FinishReason | None = None
    tool_definitions: tuple[ToolDefinition, ...] = ()
    tool_results: tuple[ToolResult, ...] = ()

    def __post_init__(self) -> None:
        messages = tuple(self.messages)
        definitions = tuple(self.tool_definitions)
        results = tuple(self.tool_results)
        if any(
            not isinstance(message, Message) or message.reasoning is not None
            for message in messages
        ):
            raise ValueError("Saved turns contain validated messages without reasoning.")
        try:
            turns = split_turns(messages, complete=True)
        except ContextError as exc:
            raise ValueError("Saved turn is incomplete or has mismatched tool results.") from exc
        if len(turns) != 1:
            raise ValueError(
                "A completed turn must contain exactly one user request and final answer."
            )
        if self.finish_reason not in {None, FinishReason.STOP}:
            raise ValueError("Only completed responses may be saved.")
        if any(not isinstance(definition, ToolDefinition) for definition in definitions):
            raise ValueError("Saved definitions must be validated tool metadata.")
        if len({definition.name for definition in definitions}) != len(definitions):
            raise ValueError("Saved tool definitions must have unique names.")
        calls = [call for message in messages for call in message.tool_calls]
        if len(calls) != len(results) or any(
            not isinstance(result, ToolResult) for result in results
        ):
            raise ValueError("Every saved tool call needs its original execution outcome.")
        names = {definition.name for definition in definitions}
        for call, result in zip(calls, results):
            if result.tool != call.name:
                raise ValueError("Saved tool outcomes must match their calls in order.")
            if call.name not in names and (
                result.error is None or result.error.code != "unknown_tool"
            ):
                raise ValueError("Known tool calls require saved definition metadata.")
        if names - {call.name for call in calls}:
            raise ValueError("Saved definitions must be referenced by this turn.")
        for message in messages:
            if message.role == "tool":
                feedback = json.loads(message.content, parse_constant=_reject_constant)
                if not isinstance(feedback, dict) or feedback.get("tool") != message.tool_name:
                    raise ValueError("Saved tool feedback must identify its tool.")
                _result(feedback, projected=True)
        object.__setattr__(self, "messages", messages)
        object.__setattr__(self, "tool_definitions", definitions)
        object.__setattr__(self, "tool_results", results)

    def to_dict(self) -> dict[str, object]:
        return {
            "messages": [_message_dict(message) for message in self.messages],
            "finish_reason": self.finish_reason,
            "tool_definitions": [asdict(definition) for definition in self.tool_definitions],
            "tool_results": [result.to_dict() for result in self.tool_results],
        }

    @classmethod
    def from_dict(cls, value: object) -> "CompletedTurn":
        if not isinstance(value, dict) or set(value) != {
            "messages",
            "finish_reason",
            "tool_definitions",
            "tool_results",
        }:
            raise ValueError("Invalid saved turn fields.")
        for field in ("messages", "tool_definitions", "tool_results"):
            if not isinstance(value[field], list):
                raise ValueError("Turn collections must be arrays.")
        definitions = []
        for definition in value["tool_definitions"]:
            if not isinstance(definition, dict) or set(definition) != {
                "name",
                "description",
                "parameters",
                "access",
            }:
                raise ValueError("Invalid saved tool definition.")
            if not isinstance(definition["parameters"], list):
                raise ValueError("Tool parameters must be an array.")
            definitions.append(
                ToolDefinition(
                    definition["name"],
                    definition["description"],
                    tuple(ToolParameter(**parameter) for parameter in definition["parameters"]),
                    access=definition["access"],
                )
            )
        reason = value["finish_reason"]
        return cls(
            tuple(_message(message) for message in value["messages"]),
            FinishReason(reason) if reason is not None else None,
            tuple(definitions),
            tuple(_result(result) for result in value["tool_results"]),
        )


def _message_dict(message: Message) -> dict[str, object]:
    result: dict[str, object] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        result["tool_calls"] = [
            {
                "name": call.name,
                "arguments": call.arguments,
                **({"call_id": call.call_id} if call.call_id is not None else {}),
            }
            for call in message.tool_calls
        ]
    if message.tool_name is not None:
        result["tool_name"] = message.tool_name
    if message.tool_call_id is not None:
        result["tool_call_id"] = message.tool_call_id
    return result


def _message(value: object) -> Message:
    if (
        not isinstance(value, dict)
        or not {"role", "content"}.issubset(value)
        or set(value) - {"role", "content", "tool_calls", "tool_name", "tool_call_id"}
    ):
        raise ValueError("Invalid saved message fields.")
    calls = value.get("tool_calls", [])
    if not isinstance(calls, list):
        raise ValueError("Tool calls must be an array.")
    for call in calls:
        if (
            not isinstance(call, dict)
            or not {"name", "arguments"}.issubset(call)
            or set(call) - {"name", "arguments", "call_id"}
        ):
            raise ValueError("Invalid saved tool call.")
    return Message(
        value["role"],
        value["content"],
        tool_calls=tuple(ToolCall(**call) for call in calls),
        tool_name=value.get("tool_name"),
        tool_call_id=value.get("tool_call_id"),
    )


def _result(value: object, *, projected: bool = False) -> ToolResult:
    if not isinstance(value, dict):
        raise ValueError("Invalid saved tool result.")
    expected = {"tool", "success", "data", "error"}
    if not expected.issubset(value) or set(value) - (
        expected | ({"projection"} if projected else set())
    ):
        raise ValueError("Invalid saved tool result fields.")
    error = value["error"]
    if error is not None and (not isinstance(error, dict) or set(error) != {"code", "message"}):
        raise ValueError("Invalid saved tool error.")
    if "projection" in value:
        projection = value["projection"]
        if (
            not isinstance(projection, dict)
            or set(projection) != {"truncated", "partial_line"}
            or projection["truncated"] is not True
            or type(projection["partial_line"]) is not bool
        ):
            raise ValueError("Invalid feedback projection metadata.")
    return ToolResult(
        value["tool"],
        value["success"],
        value["data"],
        ToolError(**error) if error is not None else None,
    )


def _reject_constant(value: str) -> None:
    raise ValueError("Non-finite JSON values are not supported.")
