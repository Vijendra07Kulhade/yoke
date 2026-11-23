import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from examples.evaluate_harness import evaluate_suite, main
from yoke.app.config import Settings
from yoke.provider import ModelResponse
from yoke.providers.fake import FakeProvider


class EvaluationTests(unittest.TestCase):
    def test_scripted_suite_uses_real_tools_without_network_or_content_in_report(self):
        with patch("yoke.providers.transport.HTTPConnection") as network:
            report = evaluate_suite(Settings("scripted", provider="fake"), scripted=True)
        network.assert_not_called()
        self.assertEqual(len(report["cases"]), 5)
        self.assertTrue(all(case["outcome"] == "pass" for case in report["cases"]))
        self.assertTrue(all(case["usage"]["responses"] >= 2 for case in report["cases"]))
        self.assertNotIn("SYNTHETIC_SECRET", json.dumps(report))
        self.assertNotIn("YO_42", json.dumps(report))
        self.assertNotIn("answer", report["cases"][0])

    def test_wrong_answer_without_evidence_is_a_failed_task(self):
        report = evaluate_suite(
            Settings("scripted", provider="fake"),
            provider_factory=lambda _: FakeProvider([ModelResponse("unsupported claim", "m", "p")]),
        )
        self.assertTrue(all(case["outcome"] == "fail" for case in report["cases"]))

    def test_scripted_cli_writes_private_report(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            status = main(["--scripted", "--output-dir", directory])
            self.assertEqual(status, 0)
            reports = list(Path(directory).glob("*.json"))
            self.assertEqual(len(reports), 1)
            self.assertEqual(reports[0].stat().st_mode & 0o777, 0o600)
