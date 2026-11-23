import unittest

from yoke.provider import ModelRequest, ModelResponse
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import RunStatus, TurnRunner


class RuntimeBoundaryTests(unittest.TestCase):
    def test_deadline_expiring_during_context_callback_stops_before_provider(self):
        now = [0.0]
        provider = FakeProvider([ModelResponse("unused", "m", "p")])
        result = TurnRunner(
            provider,
            run_timeout=1,
            monotonic=lambda: now[0],
            on_context=lambda _: now.__setitem__(0, 2.0),
        ).run(ModelRequest.from_prompt("hello"))
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "run_deadline")
        self.assertEqual(result.iterations, 0)
        self.assertEqual(provider.requests, ())

    def test_model_response_validates_its_public_contract(self):
        for fields in (
            {"content": None},
            {"model": ""},
            {"provider": None},
            {"finish_reason": "invented"},
            {"usage": {}},
            {"reasoning": 3},
            {"response_source": "unknown"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                ModelResponse(**{"content": "text", "model": "m", "provider": "p", **fields})
