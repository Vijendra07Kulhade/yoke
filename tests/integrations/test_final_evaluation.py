import tempfile
import unittest
import io
import json
from contextlib import chdir, redirect_stdout
from pathlib import Path

from examples.final_evaluation import evaluate, main


class FinalEvaluationTests(unittest.TestCase):
    def test_default_cli_fixture_location_is_available_to_model_file_policy(self):
        with tempfile.TemporaryDirectory() as directory:
            with chdir(directory), redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main([]), 0)
            self.assertEqual(json.loads(output.getvalue())["status"], "completed")

    def run_case(self, route="local", *, allow_remote=False):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return evaluate(Path(temporary.name) / "exercise", route=route, allow_remote=allow_remote)

    def test_local_complete_workflow_and_recovery_without_source_changes(self):
        report = self.run_case()
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["route"], "local")
        self.assertEqual(report["provider"], "ollama")
        self.assertEqual(report["saved_turns"], 1)
        self.assertEqual(report["files_accessed"], ["README.md", "hello.py"])
        self.assertIn("Architecture.md", report["notes_accessed"])
        self.assertTrue(report["knowledge_supplied_to_model"])
        self.assertTrue(report["sources_unchanged"])
        self.assertFalse(report["data_left_machine"])
        self.assertTrue(report["backup"]["restored_task_reference"])
        self.assertFalse(report["backup"]["external_task_store_restored"])
        self.assertFalse(report["backup"]["credential_copied"])
        self.assertEqual(report["mcp_calls"], 1)
        self.assertIn("mcp_policy_denied", report["denied_operations"])
        self.assertIn("outside_read", report["denied_operations"])
        self.assertIn("unregistered_write", report["denied_operations"])

    def test_allowed_fake_gateway_uses_same_real_tool_and_state_boundaries(self):
        report = self.run_case("enterprise", allow_remote=True)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["provider"], "gateway")
        self.assertEqual(report["fake_gateway_attempts"], 3)
        self.assertTrue(report["knowledge_supplied_to_model"])
        self.assertFalse(report["data_left_machine"])
        self.assertTrue(report["sources_unchanged"])
        self.assertTrue(report["backup"]["restored_session"])

    def test_denied_remote_does_not_construct_provider_or_save_turn(self):
        report = self.run_case("enterprise")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error_code"], "guardrail_denied")
        self.assertEqual(report["constructed_providers"], [])
        self.assertEqual(report["saved_turns"], 0)
        self.assertEqual(report["fake_gateway_attempts"], 0)
        self.assertEqual(report["mcp_calls"], 0)
        self.assertFalse(report["knowledge_supplied_to_model"])
        self.assertIn("remote_processing", report["denied_operations"])
        self.assertTrue(report["backup"]["restored_task_reference"])
