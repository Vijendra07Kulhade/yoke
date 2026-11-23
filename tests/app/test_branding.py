import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from yoke.app.config import state_directory


class BrandingTests(unittest.TestCase):
    def test_new_state_uses_yoke_and_existing_state_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            with patch("yoke.app.config.Path.cwd", return_value=Path(directory)):
                self.assertEqual(
                    state_directory("sessions"), str(Path(directory) / ".yoke/sessions")
                )
                legacy = Path(directory) / ".vk_harness/sessions"
                legacy.mkdir(parents=True)
                self.assertEqual(state_directory("sessions"), str(legacy))

    def test_new_environment_setting_wins_over_legacy(self):
        settings = {"YOKE_SESSION_DIR": "/new", "VK_HARNESS_SESSION_DIR": "/old"}
        with patch.dict(os.environ, settings, clear=True):
            self.assertEqual(state_directory("sessions"), "/new")
        with patch.dict(os.environ, {"VK_HARNESS_SESSION_DIR": "/old"}, clear=True):
            self.assertEqual(state_directory("sessions"), "/old")
