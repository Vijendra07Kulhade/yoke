import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from yoke.app.cli import main


class BackupCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "project"
        self.root.mkdir()
        (self.root / "README.md").write_text("Practice\n")
        self.archive = self.base / "backup.zip"

    def run_cli(self, arguments):
        factory = Mock(side_effect=AssertionError("Backup commands must not call a model"))
        with (
            patch.dict("os.environ", {}, clear=True),
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()) as error,
        ):
            code = main(arguments, provider_factory=factory)
        factory.assert_not_called()
        return code, output.getvalue(), error.getvalue()

    def test_backup_verify_restore_reports_scope_without_model_configuration(self):
        code, output, error = self.run_cli(
            [
                "--backup-root",
                str(self.root),
                "--include",
                "README.md",
                "--quiesced",
                "backup",
                str(self.archive),
            ]
        )
        self.assertEqual(code, 0, error)
        report = json.loads(output)
        self.assertEqual(report["file_count"], 1)
        self.assertIn("scope", report["manifest"])
        code, output, error = self.run_cli(["verify-backup", str(self.archive)])
        self.assertEqual(code, 0, error)
        self.assertTrue(json.loads(output)["validated"])
        destination = self.base / "recovered"
        code, output, error = self.run_cli(
            ["--restore-dir", str(destination), "restore", str(self.archive)]
        )
        self.assertEqual(code, 0, error)
        self.assertEqual((destination / "README.md").read_text(), "Practice\n")

    def test_missing_scope_quiescence_or_restore_destination_is_safe_failure(self):
        for arguments in (
            ["backup", str(self.archive)],
            ["--backup-root", str(self.root), "backup", str(self.archive)],
            [
                "--backup-root",
                str(self.root),
                "--include",
                "README.md",
                "backup",
                str(self.archive),
            ],
            ["restore", str(self.archive)],
        ):
            code, _, error = self.run_cli(arguments)
            self.assertEqual(code, 1, error)
        self.assertFalse(self.archive.exists())

    def test_backup_flags_do_not_enable_other_commands(self):
        code, _, error = self.run_cli(["--quiesced", "ask", "anything"])
        self.assertEqual(code, 1)
        self.assertIn("backup", error)
