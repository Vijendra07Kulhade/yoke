"""Project successful tool execution into bounded, honest model feedback."""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from yoke.context.builder import ContextBuilder
from yoke.core.contracts import Message, ModelRequest, ToolCall, ToolError, ToolResult


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _cost(value: object) -> int:
    # Tool JSON is a string nested inside the outer serialized message JSON.
    return len(encode(encode(value)))


def _too_large(call: ToolCall) -> dict[str, object]:
    return ToolResult(
        call.name, False, error=ToolError("output_too_large", "Tool output exceeds context space.")
    ).to_dict()


def _message(call: ToolCall, value: object) -> Message:
    return Message("tool", encode(value), tool_name=call.name, tool_call_id=call.call_id)


@dataclass(frozen=True)
class FeedbackBudget:
    calls: tuple[ToolCall, ...]
    allowances: tuple[int, ...]
    previous_positions: tuple[int, ...] = ()

    @classmethod
    def prepare(
        cls,
        builder: ContextBuilder,
        request: ModelRequest,
        calls: tuple[ToolCall, ...],
        *,
        previous_calls: tuple[ToolCall, ...] = (),
    ) -> "FeedbackBudget":
        """Reserve a new batch while redistributing feedback owned by this run.

        Older supplied input has no original outcome here and stays mandatory.
        Only feedback generated during this run can be projected again.
        """
        if not calls:
            raise ValueError("Feedback budgeting requires a pending tool batch.")
        messages = list(request.messages)
        positions = [index for index, message in enumerate(messages) if message.role == "tool"]
        if len(previous_calls) > len(positions):
            raise ValueError("Previous tool calls are missing their feedback messages.")
        previous_positions = tuple(positions[-len(previous_calls) :]) if previous_calls else ()
        for position, call in zip(previous_positions, previous_calls):
            message = messages[position]
            if message.tool_name != call.name or message.tool_call_id != call.call_id:
                raise ValueError("Previous tool feedback must match its calls in order.")
            messages[position] = _message(call, _too_large(call))
        placeholders = tuple(_message(call, _too_large(call)) for call in calls)
        mandatory = builder.build(
            ModelRequest((*messages, *placeholders), tools=request.tools), include_memory=False
        )
        all_calls = previous_calls + calls
        remaining = builder.max_characters - mandatory.report.used_characters
        share, remainder = divmod(remaining, len(all_calls))
        allowances = tuple(
            _cost(_too_large(call)) + share + (index < remainder)
            for index, call in enumerate(all_calls)
        )
        return cls(all_calls, allowances, previous_positions)

    def apply(self, messages: Sequence[Message], results: list[ToolResult]) -> list[Message]:
        """Replace owned earlier feedback and append the pending batch's feedback."""
        projected = self.project(results)
        current = list(messages)
        for position, message in zip(self.previous_positions, projected):
            current[position] = message
        current.extend(projected[len(self.previous_positions) :])
        return current

    def project(self, results: list[ToolResult]) -> tuple[Message, ...]:
        if len(results) != len(self.calls) or any(
            result.tool != call.name for result, call in zip(results, self.calls)
        ):
            raise ValueError("Every feedback call requires its original outcome in order.")
        full = [result.to_dict() for result in results]
        costs = [_cost(value) for value in full]
        allowances = list(self.allowances)
        unused = sum(max(0, allowance - cost) for allowance, cost in zip(allowances, costs))
        for index, cost in enumerate(costs):
            extra = min(unused, max(0, cost - allowances[index]))
            allowances[index] += extra
            unused -= extra
        projected = []
        for call, result, value, cost, allowance in zip(
            self.calls, results, full, costs, allowances
        ):
            if cost > allowance:
                value = self._file_prefix(result, allowance) or _too_large(call)
            projected.append(_message(call, value))
        return tuple(projected)

    @staticmethod
    def _file_prefix(result: ToolResult, allowance: int) -> dict[str, object] | None:
        if result.tool != "read_file" or not result.success or not isinstance(result.data, dict):
            return None
        content = result.data.get("content")
        start = result.data.get("start_line")
        source = result.data
        if not isinstance(content, str) or type(start) is not int:
            return None

        def candidate(length: int) -> dict[str, object]:
            prefix = content[:length]
            last_newline = prefix.rfind("\n")
            if last_newline >= 0:
                prefix = prefix[: last_newline + 1]
            partial = bool(prefix) and not prefix.endswith("\n")
            lines = len(prefix.splitlines())
            data = dict(source)
            data.update(
                content=prefix,
                eof=False,
                truncated=True,
                end_line=start + lines - 1 if lines else None,
                next_line=start + lines if lines and not partial else None,
            )
            return {
                "tool": result.tool,
                "success": True,
                "data": data,
                "error": None,
                "projection": {"truncated": True, "partial_line": partial},
            }

        low, high = 0, len(content)
        best = None
        while low <= high:
            middle = (low + high) // 2
            value = candidate(middle)
            if _cost(value) <= allowance:
                best = value
                low = middle + 1
            else:
                high = middle - 1
        return best
