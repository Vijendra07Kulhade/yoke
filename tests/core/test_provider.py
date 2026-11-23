import json
import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock

from yoke.app.config import Settings
from yoke.provider import FinishReason, ModelProvider, ModelRequest, ModelResponse, TokenUsage
from yoke.providers.ollama import OllamaProvider
from yoke.providers.transport import HttpResponse


class AlternativeProvider:
    """Test-only adapter for a deliberately different response schema."""

    def complete(self, request: ModelRequest, *, context=None) -> ModelResponse:
        payload = {
            "answer": "hello",
            "model_id": "alternative-model",
            "status": "finished",
            "tokens": {"in": 4, "out": 1},
        }
        return ModelResponse(
            content=payload["answer"],
            model=payload["model_id"],
            provider="alternative",
            finish_reason=FinishReason.STOP
            if payload["status"] == "finished"
            else FinishReason.OTHER,
            usage=TokenUsage(
                input_tokens=payload["tokens"]["in"], output_tokens=payload["tokens"]["out"]
            ),
        )


class ResponseContractTests(unittest.TestCase):
    def test_usage_rejects_invalid_counts_and_cache_subset(self):
        for fields in (
            {"input_tokens": -1},
            {"output_tokens": True},
            {"cached_input_tokens": "3"},
            {"input_tokens": 3, "cached_input_tokens": 4},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                TokenUsage(**fields)

    def test_cache_count_without_total_preserves_unknown_total(self):
        usage = TokenUsage(cached_input_tokens=4)
        self.assertIsNone(usage.input_tokens)
        self.assertEqual(usage.cached_input_tokens, 4)

    def test_different_payloads_produce_the_same_response_interface(self):
        transport = MagicMock()
        transport.post.return_value = HttpResponse(
            200,
            json.dumps(
                {
                    "done": True,
                    "done_reason": "stop",
                    "model": "ollama-model",
                    "message": {"role": "assistant", "content": "hello"},
                    "prompt_eval_count": 4,
                    "eval_count": 1,
                }
            ).encode(),
        )
        providers: list[ModelProvider] = [
            OllamaProvider(Settings("ollama-model"), transport=transport),
            AlternativeProvider(),
        ]
        for provider in providers:
            with self.subTest(provider=type(provider).__name__):
                response = provider.complete(ModelRequest.from_prompt("say hello"))
                self.assertIsInstance(response, ModelResponse)
                self.assertEqual(response.content, "hello")
                self.assertEqual(response.finish_reason, FinishReason.STOP)
                self.assertEqual(response.usage, TokenUsage(input_tokens=4, output_tokens=1))
                self.assertTrue(response.model)
                self.assertTrue(response.provider)

    def test_response_is_immutable(self):
        response = ModelResponse(content="hello", model="model", provider="fake")
        with self.assertRaises(FrozenInstanceError):
            response.content = "changed"
