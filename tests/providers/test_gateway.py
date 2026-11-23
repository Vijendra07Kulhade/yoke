from tests.support.gateway import ORIGIN, TOKEN, wire, wire_call
import json
import unittest
from dataclasses import asdict
from unittest.mock import MagicMock
from datetime import UTC, datetime, timedelta

from yoke.app.config import Settings
from yoke.core.errors import ModelError, ModelTimeoutError, ModelUnavailableError
from yoke.provider import FinishReason, Message, ModelRequest, ToolCall
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig
from yoke.tools.builtin import create_builtin_registry
from yoke.providers.transport import HttpResponse
from yoke.security.credentials import (
    BearerCredential,
    EnvironmentCredentialProvider,
    FakeCredentialProvider,
)


class GatewayConfigTests(unittest.TestCase):
    def test_custom_headers_are_validated_and_not_exposed_in_repr(self):
        config = GatewayConfig.from_env(
            {
                "GATEWAY_API_KEY": TOKEN,
                "GATEWAY_ALLOWED_ORIGINS": ORIGIN,
                "GATEWAY_HEADERS_JSON": '{"X-Tenant-ID":"private-tenant"}',
            }
        )
        self.assertEqual(config.headers["X-Tenant-ID"], "private-tenant")
        self.assertNotIn("private-tenant", repr(config))
        for headers in (
            {"Authorization": "override"},
            {"Host": "other.invalid"},
            {"Content-Length": "0"},
            {"X-Tenant": "secret\r\ninjected"},
            {"Bad Header": "value"},
            {"X-Tenant": "a", "x-tenant": "b"},
        ):
            with self.subTest(names=list(headers)), self.assertRaises(ValueError):
                GatewayConfig((ORIGIN,), TOKEN, headers=headers)

    def test_explicit_configuration_and_secret_repr(self):
        config = GatewayConfig.from_env(
            {
                "GATEWAY_API_KEY": TOKEN,
                "GATEWAY_ALLOWED_ORIGINS": ORIGIN,
                "GATEWAY_SUPPORTS_TOOLS": "1",
            }
        )
        self.assertNotIn(TOKEN, repr(config))
        self.assertTrue(config.supports_tools)
        self.assertEqual(config.chat_url(ORIGIN + "/llm/v1/"), ORIGIN + "/llm/v1/chat/completions")
        self.assertEqual(config.chat_url(ORIGIN + ":443/v1"), ORIGIN + "/v1/chat/completions")

    def test_invalid_destinations_fail_without_transport(self):
        config = GatewayConfig((ORIGIN,), TOKEN)
        for base in (
            None,
            "",
            "http://gateway.example.invalid/v1",
            "https://other.invalid/v1",
            ORIGIN + ":444/v1",
            "https://user:password@gateway.example.invalid/v1",
            ORIGIN + "/v1?secret=value",
            ORIGIN + "/v1#fragment",
            ORIGIN + "/../v1",
            ORIGIN + "/%2e%2e/v1",
            "\n" + ORIGIN + "/v1",
        ):
            with self.subTest(base=base), self.assertRaises(ValueError) as caught:
                config.chat_url(base)
            self.assertNotIn("password", str(caught.exception))

    def test_missing_or_injected_credentials_and_wildcards_fail(self):
        for values in (
            {},
            {"GATEWAY_ALLOWED_ORIGINS": ORIGIN},
            {"GATEWAY_ALLOWED_ORIGINS": "*", "GATEWAY_API_KEY": TOKEN},
            {"GATEWAY_ALLOWED_ORIGINS": ORIGIN, "GATEWAY_API_KEY": "secret\r\ninjected"},
            {
                "GATEWAY_ALLOWED_ORIGINS": ORIGIN,
                "GATEWAY_API_KEY": TOKEN,
                "GATEWAY_SUPPORTS_TOOLS": "maybe",
            },
        ):
            with self.subTest(fields=list(values)), self.assertRaises(ValueError):
                GatewayConfig.from_env(values)


class GatewayProviderTests(unittest.TestCase):
    def test_injected_credentials_rotate_and_extra_headers_are_redacted(self):
        credentials = FakeCredentialProvider(
            [BearerCredential("first-secret"), BearerCredential("second-secret")]
        )
        provider = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), headers={"X-Tenant-ID": "private-tenant"}),
            credentials=credentials,
            transport=self.transport,
        )
        for token in ("first-secret", "second-secret"):
            provider.complete(ModelRequest.from_prompt("hi"))
            headers = self.transport.post.call_args.kwargs["headers"]
            self.assertEqual(headers["Authorization"], "Bearer " + token)
            self.assertEqual(headers["X-Tenant-ID"], "private-tenant")
            self.assertNotIn(token, json.dumps(dict(provider.redacted_headers)))
            self.assertNotIn("private-tenant", json.dumps(dict(provider.redacted_headers)))
        self.assertEqual(credentials.calls, 2)

    def test_environment_provider_and_expired_credentials_are_checked_before_http(self):
        values = {"GATEWAY_API_KEY": "current-secret"}
        provider = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN),
            transport=self.transport,
            credentials=EnvironmentCredentialProvider(environ=values),
        )
        provider.complete(ModelRequest.from_prompt("hi"))
        values["GATEWAY_API_KEY"] = "rotated-secret"
        provider.complete(ModelRequest.from_prompt("hi"))
        self.assertEqual(
            self.transport.post.call_args.kwargs["headers"]["Authorization"],
            "Bearer rotated-secret",
        )
        expired = BearerCredential(
            "expired-secret", expires_at=datetime.now(UTC) - timedelta(seconds=1)
        )
        denied = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,)),
            transport=self.transport,
            credentials=FakeCredentialProvider([expired]),
        )
        self.transport.post.reset_mock()
        with self.assertRaises(ModelError) as caught:
            denied.complete(ModelRequest.from_prompt("hi"))
        self.assertEqual(caught.exception.code, "gateway_credentials")
        self.assertNotIn("expired-secret", str(caught.exception))
        self.transport.post.assert_not_called()

    def test_credential_provider_failure_does_not_expose_its_exception(self):
        credentials = MagicMock()
        credentials.get.side_effect = RuntimeError("PRIVATE_CREDENTIAL_PROVIDER_FAILURE " + TOKEN)
        provider = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN),
            credentials=credentials,
            transport=self.transport,
        )
        with self.assertRaises(ModelError) as caught:
            provider.complete(ModelRequest.from_prompt("hi"))
        self.assertEqual(caught.exception.code, "gateway_credentials")
        self.assertNotIn("PRIVATE", str(caught.exception))
        self.transport.post.assert_not_called()

    def setUp(self):
        self.transport = MagicMock()
        self.transport.post.return_value = wire()
        self.provider = GatewayProvider(
            Settings("selected-model", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN, supports_tools=True),
            transport=self.transport,
        )

    def test_wire_format_auth_usage_and_no_credential_in_model_payload(self):
        self.transport.post.return_value = wire(
            usage={
                "prompt_tokens": 9,
                "completion_tokens": 3,
                "prompt_tokens_details": {"cached_tokens": 4},
            }
        )
        response = self.provider.complete(ModelRequest.from_prompt("hi"))
        args, kwargs = self.transport.post.call_args
        self.assertEqual(args, (ORIGIN + "/v1/chat/completions",))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + TOKEN)
        self.assertNotIn(TOKEN, kwargs["body"].decode())
        self.assertEqual(
            json.loads(kwargs["body"]),
            {
                "model": "selected-model",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
                "n": 1,
            },
        )
        self.assertEqual(
            asdict(response.usage),
            {"input_tokens": 9, "output_tokens": 3, "cached_input_tokens": 4},
        )
        self.assertEqual(response.provider, "gateway")
        self.assertEqual(response.model, "returned-model")

    def test_missing_usage_remains_unknown(self):
        self.assertIsNone(self.provider.complete(ModelRequest.from_prompt("hi")).usage)

    def test_custom_transport_response_still_respects_byte_limit(self):
        provider = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway", max_response_bytes=10),
            config=GatewayConfig((ORIGIN,), TOKEN),
            transport=self.transport,
        )
        with self.assertRaises(ModelError) as caught:
            provider.complete(ModelRequest.from_prompt("hi"))
        self.assertEqual(caught.exception.code, "response_too_large")
        self.assertEqual(self.transport.post.call_args.kwargs["max_response_bytes"], 10)

    def test_tool_messages_without_ids_are_rejected_before_http(self):
        request = ModelRequest(
            (
                Message("user", "hi"),
                Message("assistant", "", tool_calls=(ToolCall("count_words", {"text": "hi"}),)),
                Message("tool", '{"word_count":1}', tool_name="count_words"),
            ),
            tools=create_builtin_registry().definitions(),
        )
        with self.assertRaises(ModelError):
            self.provider.complete(request)
        self.transport.post.assert_not_called()

    def test_calls_arguments_ids_and_feedback_are_translated(self):
        self.transport.post.return_value = wire(None, reason="tool_calls", calls=[wire_call()])
        tools = create_builtin_registry().definitions()
        response = self.provider.complete(ModelRequest.from_prompt("count", tools=tools))
        self.assertEqual(
            response.tool_calls, (ToolCall("count_words", {"text": "hi"}, "call-one"),)
        )
        self.transport.post.return_value = wire("one")
        self.provider.complete(
            ModelRequest(
                (
                    Message("user", "count"),
                    Message(
                        "assistant",
                        "",
                        tool_calls=response.tool_calls,
                        reasoning="PRIVATE_REASONING",
                    ),
                    Message(
                        "tool", '{"word_count":1}', tool_name="count_words", tool_call_id="call-one"
                    ),
                ),
                tools=tools,
            )
        )
        payload = json.loads(self.transport.post.call_args.kwargs["body"])
        self.assertIsInstance(payload["messages"][1]["tool_calls"][0]["function"]["arguments"], str)
        self.assertEqual(payload["messages"][2]["tool_call_id"], "call-one")
        self.assertNotIn("PRIVATE_REASONING", json.dumps(payload))
        self.assertIn("parameters", payload["tools"][0]["function"])

    def test_tool_support_requires_explicit_configuration(self):
        provider = GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN),
            transport=self.transport,
        )
        with self.assertRaises(ModelError) as caught:
            provider.complete(
                ModelRequest.from_prompt("hi", tools=create_builtin_registry().definitions())
            )
        self.assertEqual(caught.exception.code, "unsupported_capability")
        self.transport.post.assert_not_called()

    def test_truncated_calls_keep_length_reason(self):
        self.transport.post.return_value = wire(None, reason="length", calls=[wire_call()])
        response = self.provider.complete(
            ModelRequest.from_prompt("hi", tools=create_builtin_registry().definitions())
        )
        self.assertEqual(response.finish_reason, FinishReason.LENGTH)

    def test_http_errors_have_fixed_codes_omit_bodies_and_never_retry(self):
        for status, code in (
            (401, "gateway_unauthorized"),
            (403, "gateway_forbidden"),
            (429, "gateway_rate_limited"),
            (302, "gateway_http_error"),
            (503, "provider_unavailable"),
        ):
            with self.subTest(status=status):
                self.transport.post.reset_mock()
                self.transport.post.return_value = HttpResponse(
                    status, (TOKEN + " PRIVATE_BODY").encode()
                )
                with self.assertRaises(ModelError) as caught:
                    self.provider.complete(ModelRequest.from_prompt("hi"))
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn(TOKEN, str(caught.exception))
                self.assertNotIn("PRIVATE_BODY", str(caught.exception))
                self.transport.post.assert_called_once()

    def test_connection_and_timeout_errors_are_sanitized(self):
        for error, expected in (
            (TimeoutError(TOKEN), ModelTimeoutError),
            (OSError(TOKEN), ModelUnavailableError),
        ):
            self.transport.post.side_effect = error
            with self.assertRaises(expected) as caught:
                self.provider.complete(ModelRequest.from_prompt("hi"))
            self.assertNotIn(TOKEN, str(caught.exception))

    def test_malformed_payloads_usage_and_calls_fail_closed(self):
        for response in (
            HttpResponse(200, b"not-json"),
            HttpResponse(200, b"null"),
            HttpResponse(200, b'{"choices":[]}'),
            wire(usage={"prompt_tokens": True}),
            wire(usage={"prompt_tokens": 1, "prompt_tokens_details": {"cached_tokens": 2}}),
            wire(None, reason="tool_calls", calls=[wire_call("not-json")]),
            wire(None, reason="tool_calls", calls=[wire_call("[]")]),
            wire(None, reason="tool_calls", calls=[wire_call(identifier="")]),
            wire(None, reason="tool_calls", calls=[wire_call(), wire_call()]),
        ):
            with self.subTest(response=response.body[:40]):
                self.transport.post.return_value = response
                with self.assertRaises(ModelError):
                    self.provider.complete(
                        ModelRequest.from_prompt(
                            "hi", tools=create_builtin_registry().definitions()
                        )
                    )
