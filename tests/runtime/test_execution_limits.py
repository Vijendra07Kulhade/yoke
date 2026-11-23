import io
import unittest
from unittest.mock import MagicMock, patch

from yoke.core.errors import HarnessError
from yoke.provider import ModelRequest, ModelResponse
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import RunStatus, TurnRunner
from yoke.providers.transport import StdlibHttpTransport


class ExecutionLimitTests(unittest.TestCase):
    def test_response_bytes_are_bounded_with_or_without_declared_length(self):
        for declared in (None, "3", "4", "99999", "invalid"):
            for body in (b"abc", b"abcd"):
                with self.subTest(declared=declared, body=body):
                    connection = MagicMock()
                    response = connection.getresponse.return_value
                    response.status = 200
                    response.getheader.return_value = declared
                    source = io.BytesIO(body)
                    response.read1.side_effect = source.read
                    with patch("yoke.providers.transport.HTTPConnection", return_value=connection):
                        if len(body) > 3 or declared in {"4", "99999"}:
                            with self.assertRaises(HarnessError) as caught:
                                StdlibHttpTransport().post(
                                    "http://localhost",
                                    body=b"",
                                    headers={},
                                    timeout=1,
                                    max_response_bytes=3,
                                )
                            self.assertEqual(caught.exception.code, "response_too_large")
                        else:
                            result = StdlibHttpTransport().post(
                                "http://localhost",
                                body=b"",
                                headers={},
                                timeout=1,
                                max_response_bytes=3,
                            )
                            self.assertEqual(result.body, body)
                    self.assertLessEqual(source.tell(), 4)
                    connection.close.assert_called_once()

    def test_late_provider_response_does_not_complete(self):
        now = [0.0]

        class LateProvider:
            def complete(self, request, *, context=None):
                now[0] = 2.0
                return ModelResponse("late", "m", "p")

        result = TurnRunner(LateProvider(), run_timeout=1, monotonic=lambda: now[0]).run(
            ModelRequest.from_prompt("hi")
        )
        self.assertEqual(result.status, RunStatus.FAILED)
        self.assertEqual(result.error_code, "run_deadline")
        self.assertEqual(result.iterations, 1)

    def test_each_turn_has_a_fresh_budget(self):
        now = [0.0]
        runner = TurnRunner(
            FakeProvider([ModelResponse("one", "m", "p"), ModelResponse("two", "m", "p")]),
            run_timeout=1,
            monotonic=lambda: now[0],
        )
        self.assertEqual(runner.run(ModelRequest.from_prompt("hi")).status, RunStatus.COMPLETED)
        now[0] = 100.0
        self.assertEqual(runner.run(ModelRequest.from_prompt("again")).status, RunStatus.COMPLETED)
