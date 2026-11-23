"""Synchronous Ollama adapter; its transport rules stay provider-specific."""

import json

from yoke.core.contracts import ExecutionContext
from http.client import HTTPException
from urllib.parse import urlsplit

from yoke.app.config import Settings
from yoke.core.contracts import (
    FinishReason,
    Message,
    ModelRequest,
    ModelResponse,
    TokenUsage,
    ToolCall,
)
from yoke.core.errors import ModelError, ModelTimeoutError, ModelUnavailableError
from yoke.providers.transport import HttpTransport, StdlibHttpTransport
from yoke.core.errors import ResponseLimitError


class OllamaProvider:
    def __init__(self, settings: Settings, *, transport: HttpTransport | None = None) -> None:
        self.settings = settings
        self._transport = StdlibHttpTransport() if transport is None else transport
        self._chat_url = _chat_url(settings.base_url)
        self._tool_support_verified = False

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        if request.tools:
            self._ensure_tool_support(context)
        elif any(message.tool_calls or message.role == "tool" for message in request.messages):
            raise ModelError("Tool messages require enabled tool definitions.")
        payload = {
            "model": self.settings.model,
            "messages": [_wire_message(message) for message in request.messages],
            "stream": False,
        }
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.schema()["input_schema"],
                    },
                }
                for tool in request.tools
            ]
        response = _model_response(
            self._post(self._chat_url, payload, context), requested_model=self.settings.model
        )
        if (
            response.tool_calls
            and not request.tools
            and response.finish_reason != FinishReason.LENGTH
        ):
            raise ModelError("Model returned tool calls but tools were not enabled.")
        return response

    def _ensure_tool_support(self, context: ExecutionContext | None = None) -> None:
        if self._tool_support_verified:
            return
        body = self._post(
            self._chat_url.removesuffix("/api/chat") + "/api/show",
            {"model": self.settings.model},
            context,
        )
        try:
            data = json.loads(body, parse_constant=_reject_constant)
            capabilities = data["capabilities"]
            if not isinstance(capabilities, list) or any(
                not isinstance(value, str) for value in capabilities
            ):
                raise ValueError("Malformed capabilities.")
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError) as exc:
            raise ModelError(
                "Cannot verify model tool support: invalid Ollama capabilities response."
            ) from exc
        if "tools" not in capabilities:
            raise ModelError(
                "Selected model does not advertise tool calling. Stop and choose an installed "
                "tool-capable model from 'ollama list'; no model was downloaded.",
                code="unsupported_capability",
            )
        self._tool_support_verified = True

    def _post(
        self, url: str, payload: dict[str, object], context: ExecutionContext | None = None
    ) -> bytes:
        try:
            if context is not None:
                context.check()
            response = self._transport.post(
                url,
                body=json.dumps(payload, allow_nan=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                timeout=self.settings.request_timeout,
                max_response_bytes=self.settings.max_response_bytes,
                context=context,
            )
            if context is not None:
                context.check()
            if len(response.body) > self.settings.max_response_bytes:
                raise ResponseLimitError("Response exceeds the configured byte limit.")
        except ResponseLimitError as exc:
            raise ModelError(str(exc), code=exc.code) from exc
        except TimeoutError as exc:
            raise ModelTimeoutError(
                f"Ollama timed out after {self.settings.request_timeout:g} seconds of socket inactivity. "
                "Try a shorter prompt or configure --request-timeout."
            ) from exc
        except (OSError, HTTPException) as exc:
            raise ModelUnavailableError(
                "Cannot connect to Ollama. Check OLLAMA_BASE_URL and the server."
            ) from exc
        if response.status != 200:
            guidance = "Check the server and installed model."
            if response.status in {400, 404}:
                guidance = (
                    "Check model selection and the Ollama base URL. Run 'ollama list' and set "
                    "OLLAMA_MODEL (or MODEL_NAME, which takes precedence) to an exact installed name."
                )
            raise ModelError(f"Ollama returned HTTP {response.status}. {guidance}")
        return response.body


def _chat_url(base_url: str | None) -> str:
    base_url = "http://localhost:11434" if base_url is None else base_url
    try:
        url = urlsplit(base_url)
        port = url.port
        valid = (
            url.scheme in {"http", "https"}
            and url.hostname in {"localhost", "127.0.0.1", "::1"}
            and url.username is None
            and url.password is None
            and url.path in {"", "/"}
            and not url.query
            and not url.fragment
            and port != 0
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Ollama base URL must be a loopback HTTP(S) URL without a path.")
    return base_url.rstrip("/") + "/api/chat"


def _model_response(body: bytes, *, requested_model: str) -> ModelResponse:
    try:
        data = json.loads(body, parse_constant=_reject_constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ModelError("Ollama returned invalid JSON.") from exc
    if not isinstance(data, dict) or data.get("done") is not True or "error" in data:
        raise ModelError("Ollama returned an unexpected chat response.")
    message = data.get("message")
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise ModelError("Ollama returned an unexpected chat response.")
    calls = _tool_calls(message.get("tool_calls", []))
    content = message.get("content", "" if calls else None)
    if not isinstance(content, str):
        raise ModelError("Ollama returned an unexpected chat response.")
    reasoning = message.get("thinking")
    if reasoning is not None and not isinstance(reasoning, str):
        raise ModelError("Ollama returned invalid continuation metadata.")
    model = data.get("model", requested_model)
    if not isinstance(model, str) or not model.strip():
        raise ModelError("Ollama returned an invalid model identifier.")
    reason = data.get("done_reason")
    if reason is not None and not isinstance(reason, str):
        raise ModelError("Ollama returned an invalid finish reason.")
    finish_reason = None
    if reason is not None:
        finish_reason = {"stop": FinishReason.STOP, "length": FinishReason.LENGTH}.get(
            reason, FinishReason.OTHER
        )
    if calls and finish_reason in {None, FinishReason.STOP}:
        finish_reason = FinishReason.TOOL_CALLS
    input_tokens = _token_count(data, "prompt_eval_count")
    output_tokens = _token_count(data, "eval_count")
    cached_input_tokens = _token_count(data, "prompt_eval_cached_count")
    usage = None
    if any(value is not None for value in (input_tokens, output_tokens, cached_input_tokens)):
        try:
            usage = TokenUsage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_input_tokens=cached_input_tokens,
            )
        except ValueError as exc:
            raise ModelError("Ollama returned invalid token usage.") from exc
    return ModelResponse(
        content=content,
        model=model,
        provider="ollama",
        finish_reason=finish_reason,
        usage=usage,
        tool_calls=calls,
        reasoning=reasoning,
    )


def _tool_calls(raw_calls: object) -> tuple[ToolCall, ...]:
    if raw_calls is None:
        return ()
    if not isinstance(raw_calls, list):
        raise ModelError("Ollama returned malformed tool calls.")
    calls = []
    try:
        for raw in raw_calls:
            if not isinstance(raw, dict) or raw.get("type", "function") != "function":
                raise ValueError("Invalid tool call.")
            function = raw["function"]
            if not isinstance(function, dict) or not isinstance(function.get("arguments"), dict):
                raise TypeError("Tool function arguments must be a JSON object.")
            calls.append(ToolCall(function["name"], function["arguments"], call_id=raw.get("id")))
    except (ValueError, TypeError, KeyError) as exc:
        raise ModelError("Ollama returned malformed tool calls.") from exc
    return tuple(calls)


def _reject_constant(_value: str) -> None:
    raise ValueError("Ollama returned a non-finite JSON number.")


def _wire_message(message: Message) -> dict[str, object]:
    result: dict[str, object] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        result["tool_calls"] = [
            {
                **({"id": call.call_id} if call.call_id else {}),
                "type": "function",
                "function": {
                    "index": index,
                    "name": call.name,
                    "arguments": call.arguments,
                },
            }
            for index, call in enumerate(message.tool_calls)
        ]
    if message.role == "tool":
        result["tool_name"] = message.tool_name
        if message.tool_call_id:
            result["tool_call_id"] = message.tool_call_id
    if message.reasoning is not None:
        result["thinking"] = message.reasoning
    return result


def _token_count(data: dict[str, object], field: str) -> int | None:
    value = data.get(field)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ModelError("Ollama returned invalid token usage.")
    return value
