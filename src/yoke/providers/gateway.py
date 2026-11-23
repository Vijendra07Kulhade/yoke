"""Non-streaming gateway adapter for the OpenAI-compatible Chat Completions subset."""

import json
from collections.abc import Mapping
from http.client import HTTPException
from types import MappingProxyType

from yoke.app.config import Settings
from yoke.core.contracts import (
    ExecutionContext,
    FinishReason,
    Message,
    ModelRequest,
    ModelResponse,
    TokenUsage,
    ToolCall,
)
from yoke.core.errors import (
    ModelError,
    ModelTimeoutError,
    ModelUnavailableError,
    ResponseLimitError,
)
from yoke.providers.transport import HttpTransport, StdlibHttpTransport
from yoke.security.credentials import (
    BearerCredential,
    CredentialProvider,
    EnvironmentCredentialProvider,
    redact_headers,
)
from yoke.providers.gateway_config import GatewayConfig


class GatewayProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        config: GatewayConfig | None = None,
        transport: HttpTransport | None = None,
        credentials: CredentialProvider | None = None,
    ) -> None:
        if settings.provider != "gateway":
            raise ValueError(
                "Remote gateway use requires explicit MODEL_PROVIDER=gateway selection."
            )
        self.settings = settings
        self._config = GatewayConfig.from_env() if config is None else config
        self._chat_url = self._config.chat_url(settings.base_url)
        self._transport = StdlibHttpTransport() if transport is None else transport
        if credentials is not None:
            self._credentials = credentials
        elif config is not None and config.api_key is not None:
            # Compatibility for Python callers supplying the earlier config snapshot.
            self._credentials = EnvironmentCredentialProvider(
                environ={"GATEWAY_API_KEY": config.api_key}
            )
        else:
            self._credentials = EnvironmentCredentialProvider()
        self._redacted_headers = redact_headers(
            {"Content-Type": "application/json", "Authorization": "", **self._config.headers}
        )

    @property
    def redacted_headers(self) -> Mapping[str, str]:
        """Header names only; every configured value is masked, including custom fields."""
        return MappingProxyType(dict(self._redacted_headers))

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        if request.tools and not self._config.supports_tools:
            raise ModelError(
                "Gateway tool support is not enabled; confirm the selected model supports it before setting GATEWAY_SUPPORTS_TOOLS=1.",
                code="unsupported_capability",
            )
        if not request.tools and any(
            message.tool_calls or message.role == "tool" for message in request.messages
        ):
            raise ModelError(
                "Tool history requires enabled tool definitions.", code="tool_calls_disabled"
            )
        payload: dict[str, object] = {
            "model": self.settings.model,
            "messages": [_wire_message(message) for message in request.messages],
            "stream": False,
            "n": 1,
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
            self._post(payload, context), requested_model=self.settings.model
        )
        if (
            response.tool_calls
            and not request.tools
            and response.finish_reason != FinishReason.LENGTH
        ):
            raise ModelError(
                "Gateway returned tool calls when tools were not enabled.",
                code="tool_calls_disabled",
            )
        return response

    def _post(self, payload: dict[str, object], context: ExecutionContext | None) -> bytes:
        try:
            if context is not None:
                context.check()
            try:
                credential = self._credentials.get()
                if not isinstance(credential, BearerCredential):
                    raise ValueError("Invalid credential provider result.")
                credential.ensure_valid()
            except Exception as exc:
                raise ModelError(
                    "Gateway credentials are unavailable, invalid, or expired; obtain a valid scoped credential.",
                    code="gateway_credentials",
                ) from exc
            headers = {
                "Content-Type": "application/json",
                **self._config.headers,
                "Authorization": "Bearer " + credential.token,
            }
            self._redacted_headers = redact_headers(headers)
            if context is not None:
                context.check()
            response = self._transport.post(
                self._chat_url,
                body=json.dumps(payload, allow_nan=False).encode("utf-8"),
                headers=headers,
                timeout=self.settings.request_timeout,
                max_response_bytes=self.settings.max_response_bytes,
                context=context,
            )
            if context is not None:
                context.check()
            if len(response.body) > self.settings.max_response_bytes:
                raise ResponseLimitError("Gateway response exceeds the configured byte limit.")
        except ResponseLimitError as exc:
            raise ModelError(
                "Gateway response exceeds the configured byte limit.", code=exc.code
            ) from exc
        except TimeoutError as exc:
            raise ModelTimeoutError(
                "Gateway request timed out; no automatic retry was made."
            ) from exc
        except (OSError, HTTPException) as exc:
            raise ModelUnavailableError(
                "Cannot reach the configured gateway; check connectivity and TLS configuration."
            ) from exc
        if response.status == 401:
            raise ModelError(
                "Gateway authentication failed (unauthorized); check or renew the credential.",
                code="gateway_unauthorized",
            )
        if response.status == 403:
            raise ModelError(
                "Gateway access is forbidden; check model, tenant, and operation permissions.",
                code="gateway_forbidden",
            )
        if response.status == 429:
            raise ModelError(
                "Gateway rate limit reached; no automatic retry was made.",
                code="gateway_rate_limited",
            )
        if 500 <= response.status <= 599:
            raise ModelUnavailableError(
                "Gateway service is unavailable; no automatic retry was made."
            )
        if response.status != 200:
            raise ModelError(
                "Gateway rejected the request or returned an unsupported HTTP status; redirects are not followed.",
                code="gateway_http_error",
            )
        return response.body


def _wire_message(message: Message) -> dict[str, object]:
    result: dict[str, object] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        identifiers = [call.call_id for call in message.tool_calls]
        if any(identifier is None for identifier in identifiers) or len(set(identifiers)) != len(
            identifiers
        ):
            raise ModelError("Gateway tool calls require unique IDs within each batch.")
        result["tool_calls"] = [
            {
                "id": call.call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, allow_nan=False),
                },
            }
            for call in message.tool_calls
        ]
    if message.role == "tool":
        if message.tool_call_id is None:
            raise ModelError("Gateway tool results require their original call ID.")
        result["tool_call_id"] = message.tool_call_id
    # Provider-specific reasoning is never sent as an instruction or credential.
    return result


def _model_response(body: bytes, *, requested_model: str) -> ModelResponse:
    try:
        data = json.loads(body, parse_constant=_reject_constant)
        if not isinstance(data, dict) or "error" in data:
            raise ValueError("Invalid completion envelope.")
        choices = data["choices"]
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ValueError("Expected one completion choice.")
        choice = choices[0]
        index = choice.get("index", 0)
        if type(index) is not int or index != 0:
            raise ValueError("Invalid choice index.")
        message = choice["message"]
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise ValueError("Invalid assistant message.")
        calls = _tool_calls(message.get("tool_calls", []))
        content = message.get("content")
        if content is None and calls:
            content = ""
        if not isinstance(content, str):
            raise ValueError("Expected assistant text or a tool batch.")
        raw_reason = choice.get("finish_reason")
        if raw_reason is not None and not isinstance(raw_reason, str):
            raise ValueError("Invalid finish reason.")
        reason = (
            None
            if raw_reason is None
            else {
                "stop": FinishReason.STOP,
                "length": FinishReason.LENGTH,
                "tool_calls": FinishReason.TOOL_CALLS,
            }.get(raw_reason, FinishReason.OTHER)
        )
        if calls and reason in {None, FinishReason.STOP}:
            reason = FinishReason.TOOL_CALLS
        return ModelResponse(
            content,
            data.get("model", requested_model),
            "gateway",
            finish_reason=reason,
            usage=_usage(data.get("usage")),
            tool_calls=calls,
        )
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError) as exc:
        raise ModelError(
            "Gateway returned a malformed or unsupported Chat Completions response.",
            code="gateway_response",
        ) from exc


def _tool_calls(value: object) -> tuple[ToolCall, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("Tool calls must be an array.")
    calls = []
    identifiers = set()
    for raw in value:
        if not isinstance(raw, dict) or raw.get("type") != "function":
            raise ValueError("Only function tool calls are supported.")
        identifier = raw["id"]
        if not isinstance(identifier, str) or not identifier or identifier in identifiers:
            raise ValueError("Tool call IDs must be nonempty and unique.")
        function = raw["function"]
        if not isinstance(function, dict) or not isinstance(function.get("arguments"), str):
            raise ValueError("Function arguments must be encoded JSON.")
        arguments = json.loads(function["arguments"], parse_constant=_reject_constant)
        if not isinstance(arguments, dict):
            raise ValueError("Function arguments must decode to an object.")
        calls.append(ToolCall(function["name"], arguments, call_id=identifier))
        identifiers.add(identifier)
    return tuple(calls)


def _usage(value: object) -> TokenUsage | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Invalid usage envelope.")
    details = value.get("prompt_tokens_details")
    if details is not None and not isinstance(details, dict):
        raise ValueError("Invalid cached-token details.")
    cached = details.get("cached_tokens") if details is not None else None
    counts = (value.get("prompt_tokens"), value.get("completion_tokens"), cached)
    if all(count is None for count in counts):
        return None
    return TokenUsage(*counts)


def _reject_constant(value: str) -> None:
    raise ValueError("Non-finite JSON numbers are unsupported.")
