import io
import json
import unittest
from unittest.mock import MagicMock, patch

from yoke.app.config import Settings
from yoke.provider import (
    FinishReason,
    Message,
    ModelError,
    ModelRequest,
    ModelResponse,
    ModelTimeoutError,
    ModelUnavailableError,
    TokenUsage,
)
from yoke.providers.ollama import OllamaProvider
from yoke.providers.transport import HttpResponse


class ProviderTests(unittest.TestCase):
    def test_configured_timeout_and_typed_errors_without_retries(self):
        transport = MagicMock()
        provider = OllamaProvider(Settings("m", request_timeout=2.5), transport=transport)
        for failure, expected, code in (
            (TimeoutError(), ModelTimeoutError, "request_timeout"),
            (ConnectionRefusedError(), ModelUnavailableError, "provider_unavailable"),
        ):
            transport.reset_mock()
            transport.post.side_effect = failure
            with self.subTest(error=expected), self.assertRaises(expected) as caught:
                provider.complete(ModelRequest.from_prompt("hi"))
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(transport.post.call_count, 1)
            self.assertEqual(transport.post.call_args.kwargs["timeout"], 2.5)

    def test_serializes_typed_messages_in_order(self):
        request = ModelRequest(
            (
                Message("system", "Be brief."),
                Message("user", "Hi"),
                Message("assistant", "Hello"),
                Message("user", "Explain café"),
            )
        )
        self.provider.complete(request)
        payload = json.loads(self.connection.request.call_args.kwargs["body"])
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": "Be brief."},
                {"role": "user", "content": "Hi"},
                {"role": "assistant", "content": "Hello"},
                {"role": "user", "content": "Explain café"},
            ],
        )
        self.assertFalse(payload["stream"])

    def test_cache_only_usage_does_not_invent_total_input(self):
        self.body = json.dumps(
            {
                "done": True,
                "message": {"role": "assistant", "content": "answer"},
                "prompt_eval_cached_count": 7,
            }
        ).encode()
        self.assertEqual(
            self.provider.complete(ModelRequest.from_prompt("hello")).usage,
            TokenUsage(cached_input_tokens=7),
        )

    def test_normalizes_prompt_cache_count(self):
        self.body = json.dumps(
            {
                "done": True,
                "message": {"role": "assistant", "content": "answer"},
                "prompt_eval_count": 10,
                "prompt_eval_cached_count": 7,
                "eval_count": 3,
            }
        ).encode()
        self.assertEqual(
            self.provider.complete(ModelRequest.from_prompt("hello")).usage, TokenUsage(10, 3, 7)
        )

    def test_rejects_cache_count_larger_than_input(self):
        self.body = json.dumps(
            {
                "done": True,
                "message": {"role": "assistant", "content": "answer"},
                "prompt_eval_count": 3,
                "prompt_eval_cached_count": 7,
            }
        ).encode()
        with self.assertRaises(ModelError):
            self.provider.complete(ModelRequest.from_prompt("hello"))

    def test_adapter_with_injected_transport(self):
        transport = MagicMock()
        transport.post.return_value = HttpResponse(
            200, b'{"done":true,"message":{"role":"assistant","content":"offline answer"}}'
        )
        provider = OllamaProvider(Settings("model"), transport=transport)
        self.assertEqual(
            provider.complete(ModelRequest.from_prompt("hello")),
            ModelResponse(content="offline answer", model="model", provider="ollama"),
        )
        args, kwargs = transport.post.call_args
        self.assertEqual(args, ("http://localhost:11434/api/chat",))
        self.assertEqual(json.loads(kwargs["body"])["model"], "model")
        self.connection_class.assert_not_called()

    def setUp(self):
        self.connection_patch = patch("yoke.providers.transport.HTTPConnection")
        self.connection_class = self.connection_patch.start()
        self.addCleanup(self.connection_patch.stop)
        self.connection = self.connection_class.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.body = json.dumps(
            {
                "message": {"role": "assistant", "content": "Hello learner!"},
                "done": True,
            }
        ).encode()
        self.response.getheader.return_value = None
        self.connection.request.side_effect = self._start_body
        self.response.read1.side_effect = lambda size: self._body_stream.read(size)
        self.provider = OllamaProvider(Settings("installed:tag"))

    def _start_body(self, *args, **kwargs):
        self._body_stream = io.BytesIO(self.body)

    def test_chat_contract_and_unicode(self):
        self.assertEqual(
            self.provider.complete(ModelRequest.from_prompt("Explain café")),
            ModelResponse(content="Hello learner!", model="installed:tag", provider="ollama"),
        )
        self.connection_class.assert_called_once_with("localhost", 11434, timeout=120)
        args, kwargs = self.connection.request.call_args
        self.assertEqual(args, ("POST", "/api/chat"))
        self.assertEqual(
            json.loads(kwargs["body"]),
            {
                "model": "installed:tag",
                "stream": False,
                "messages": [{"role": "user", "content": "Explain café"}],
            },
        )
        self.assertEqual(kwargs["headers"], {"Content-Type": "application/json"})
        self.connection.close.assert_called_once()

    def test_normalizes_response_metadata(self):
        self.body = json.dumps(
            {
                "model": "actual:model",
                "done": True,
                "done_reason": "length",
                "message": {"role": "assistant", "content": "partial answer"},
                "prompt_eval_count": 12,
                "eval_count": 5,
            }
        ).encode()
        self.assertEqual(
            self.provider.complete(ModelRequest.from_prompt("hello")),
            ModelResponse(
                content="partial answer",
                model="actual:model",
                provider="ollama",
                finish_reason=FinishReason.LENGTH,
                usage=TokenUsage(input_tokens=12, output_tokens=5),
            ),
        )

    def test_finish_reasons_are_normalized(self):
        for raw, expected in (
            ("stop", FinishReason.STOP),
            ("length", FinishReason.LENGTH),
            ("new-provider-reason", FinishReason.OTHER),
            (None, None),
        ):
            with self.subTest(reason=raw):
                self.body = json.dumps(
                    {
                        "done": True,
                        "done_reason": raw,
                        "message": {"role": "assistant", "content": ""},
                    }
                ).encode()
                result = self.provider.complete(ModelRequest.from_prompt("hello"))
                self.assertEqual(result.finish_reason, expected)
                self.assertIsNone(result.usage)
                self.assertEqual(result.content, "")

    def test_partial_usage_does_not_invent_token_counts(self):
        self.body = json.dumps(
            {
                "done": True,
                "message": {"role": "assistant", "content": "hi"},
                "eval_count": 0,
            }
        ).encode()
        self.assertEqual(
            self.provider.complete(ModelRequest.from_prompt("hello")).usage,
            TokenUsage(output_tokens=0),
        )

    def test_rejects_invalid_optional_metadata(self):
        for field, value in (
            ("eval_count", -1),
            ("eval_count", True),
            ("prompt_eval_count", "12"),
            ("eval_count", 1.5),
            ("model", []),
            ("model", ""),
            ("done_reason", {}),
            ("prompt_eval_cached_count", -1),
            ("prompt_eval_cached_count", True),
        ):
            with self.subTest(field=field, value=value):
                self.body = json.dumps(
                    {
                        "done": True,
                        "message": {"role": "assistant", "content": "hi"},
                        field: value,
                    }
                ).encode()
                with self.assertRaises(ModelError):
                    self.provider.complete(ModelRequest.from_prompt("hello"))

    def test_empty_prompt_does_not_connect(self):
        with self.assertRaisesRegex(ValueError, "prompt"):
            self.provider.complete(ModelRequest.from_prompt("  "))
        self.connection_class.assert_not_called()

    def test_http_failure_does_not_expose_response_body(self):
        self.response.status = 404
        self.body = b"sensitive server details"
        with self.assertRaisesRegex(ModelError, "HTTP 404") as caught:
            self.provider.complete(ModelRequest.from_prompt("hello"))
        self.assertNotIn("sensitive", str(caught.exception))
        self.assertIn("ollama list", str(caught.exception))
        self.assertIn("MODEL_NAME", str(caught.exception))
        self.connection.close.assert_called_once()

    def test_invalid_model_request_has_selection_guidance(self):
        self.response.status = 400
        with self.assertRaisesRegex(ModelError, "HTTP 400") as caught:
            self.provider.complete(ModelRequest.from_prompt("hello"))
        self.assertIn("ollama list", str(caught.exception))
        self.assertIn("OLLAMA_MODEL", str(caught.exception))

    def test_other_http_errors_keep_the_status(self):
        self.response.status = 500
        with self.assertRaisesRegex(ModelError, "HTTP 500"):
            self.provider.complete(ModelRequest.from_prompt("hello"))

    def test_network_failures(self):
        for error in (ConnectionRefusedError(), TimeoutError()):
            with self.subTest(error=error):
                self.connection.request.side_effect = error
                with self.assertRaisesRegex(ModelError, "connect|timed out"):
                    self.provider.complete(ModelRequest.from_prompt("hello"))
        self.assertEqual(self.connection.close.call_count, 2)

    def test_invalid_response_shapes(self):
        for body in (
            b"not json",
            b"\xff",
            b"null",
            b"[]",
            b"{}",
            b'{"error":"private details"}',
            b'{"done":false,"message":{"role":"assistant","content":"x"}}',
            b'{"done":true,"message":null}',
            b'{"done":true,"message":{"role":"user","content":"x"}}',
            b'{"done":true,"message":{"role":"assistant","content":42}}',
        ):
            with self.subTest(body=body), self.assertRaises(ModelError):
                self.body = body
                self.provider.complete(ModelRequest.from_prompt("hello"))
