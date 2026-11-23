import json
import unittest
from dataclasses import asdict
from unittest.mock import MagicMock

from yoke.app.config import Settings
from yoke.core.errors import HarnessError, ModelTimeoutError
from yoke.runtime.limits import RunBudget
from yoke.provider import FinishReason, ModelRequest, ModelResponse, TokenUsage, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.providers.ollama import OllamaProvider
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig
from yoke.tools.builtin import create_builtin_registry
from yoke.providers.transport import HttpResponse
from tests.support.gateway import ORIGIN, TOKEN, wire, wire_call


class ProviderContracts:
    """Reusable behavioral cases; each adapter implements its fixture factory."""

    def test_text_empty_usage_and_finish_contract(self):
        for text, usage, reason in (
            ("hello", None, None),
            ("", TokenUsage(input_tokens=0), FinishReason.STOP),
            ("partial", TokenUsage(4, 2, 1), FinishReason.LENGTH),
            ("other", None, FinishReason.OTHER),
        ):
            with self.subTest(text=text, reason=reason):
                expected = ModelResponse(text, "m", "p", finish_reason=reason, usage=usage)
                actual = self.make_provider(expected).complete(ModelRequest.from_prompt("hi"))
                self.assertEqual(actual.content, text)
                self.assertEqual(actual.usage, usage)
                self.assertEqual(actual.finish_reason, reason)

    def test_structured_calls_preserve_ids_and_truncation(self):
        tools = create_builtin_registry().definitions()
        calls = (ToolCall("count_words", {"text": "hello"}, "call-one"),)
        for reason in (FinishReason.TOOL_CALLS, FinishReason.LENGTH):
            with self.subTest(reason=reason):
                expected = ModelResponse("", "m", "p", finish_reason=reason, tool_calls=calls)
                actual = self.make_provider(expected, tools=True).complete(
                    ModelRequest.from_prompt("hi", tools=tools)
                )
                self.assertEqual(actual.tool_calls, calls)
                self.assertEqual(actual.finish_reason, reason)

    def test_expired_context_is_honored_and_provider_timeouts_are_safe(self):
        now = [0.0]
        budget = RunBudget(1, monotonic=lambda: now[0])
        now[0] = 2.0
        with self.assertRaises(HarnessError) as caught:
            self.make_provider(ModelResponse("hello", "m", "p")).complete(
                ModelRequest.from_prompt("hi"), context=budget
            )
        self.assertEqual(caught.exception.code, "run_deadline")
        with self.assertRaises(ModelTimeoutError):
            self.make_timeout_provider().complete(ModelRequest.from_prompt("hi"))


class FakeProviderContracts(ProviderContracts, unittest.TestCase):
    def make_provider(self, response, *, tools=False):
        return FakeProvider([response])

    def make_timeout_provider(self):
        return FakeProvider([ModelTimeoutError("Safe timeout")])


class OllamaProviderContracts(ProviderContracts, unittest.TestCase):
    def make_provider(self, response, *, tools=False):
        message = {"role": "assistant", "content": response.content}
        if response.tool_calls:
            message["tool_calls"] = [
                {"id": call.call_id, "function": {"name": call.name, "arguments": call.arguments}}
                for call in response.tool_calls
            ]
        payload = {"done": True, "message": message}
        if response.finish_reason is not None:
            payload["done_reason"] = (
                "stop"
                if response.finish_reason == FinishReason.TOOL_CALLS
                else response.finish_reason.value
            )
        if response.usage is not None:
            usage = asdict(response.usage)
            for key, wire in (
                ("input_tokens", "prompt_eval_count"),
                ("output_tokens", "eval_count"),
                ("cached_input_tokens", "prompt_eval_cached_count"),
            ):
                if usage[key] is not None:
                    payload[wire] = usage[key]
        transport = MagicMock()
        responses = [HttpResponse(200, json.dumps(payload).encode())]
        if tools:
            responses.insert(0, HttpResponse(200, b'{"capabilities":["tools"]}'))
        transport.post.side_effect = responses
        return OllamaProvider(Settings("m"), transport=transport)

    def make_timeout_provider(self):
        transport = MagicMock()
        transport.post.side_effect = TimeoutError("PRIVATE")
        return OllamaProvider(Settings("m"), transport=transport)


class GatewayProviderContracts(ProviderContracts, unittest.TestCase):
    def make_provider(self, response, *, tools=False):
        transport = MagicMock()
        usage = response.usage
        extra = {}
        if usage is not None:
            extra["usage"] = {
                "prompt_tokens": usage.input_tokens,
                "completion_tokens": usage.output_tokens,
                "prompt_tokens_details": {"cached_tokens": usage.cached_input_tokens},
            }
        calls = [
            wire_call(json.dumps(call.arguments), identifier=call.call_id)
            for call in response.tool_calls
        ]
        transport.post.return_value = wire(
            response.content,
            reason=response.finish_reason.value if response.finish_reason is not None else None,
            calls=calls or None,
            **extra,
        )
        return GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN, tools),
            transport=transport,
        )

    def make_timeout_provider(self):
        transport = MagicMock()
        transport.post.side_effect = TimeoutError("PRIVATE")
        return GatewayProvider(
            Settings("m", ORIGIN + "/v1", "gateway"),
            config=GatewayConfig((ORIGIN,), TOKEN),
            transport=transport,
        )
