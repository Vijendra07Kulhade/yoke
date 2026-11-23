import unittest

from yoke.app.config import Settings
from yoke.providers.ollama import OllamaProvider


class SettingsTests(unittest.TestCase):
    def test_request_timeout_is_configurable_and_validated(self):
        self.assertEqual(Settings.from_env({"MODEL_NAME": "m"}).request_timeout, 120)
        self.assertEqual(
            Settings.from_env({"MODEL_NAME": "m", "MODEL_REQUEST_TIMEOUT": "2.5"}).request_timeout,
            2.5,
        )
        for timeout in (0, -1, True, float("nan"), float("inf")):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                Settings("m", request_timeout=timeout)
        with self.assertRaisesRegex(ValueError, "MODEL_REQUEST_TIMEOUT"):
            Settings.from_env({"MODEL_NAME": "m", "MODEL_REQUEST_TIMEOUT": "PRIVATE_INVALID"})

    def test_environment_configuration(self):
        settings = Settings.from_env({"OLLAMA_MODEL": "installed:tag"})
        self.assertEqual(settings.model, "installed:tag")
        self.assertEqual(settings.base_url, "http://localhost:11434")
        self.assertEqual(
            Settings.from_env(
                {"OLLAMA_MODEL": "other", "OLLAMA_BASE_URL": "http://127.0.0.1:1234/"}
            ).base_url,
            "http://127.0.0.1:1234/",
        )

    def test_missing_model_is_actionable(self):
        with self.assertRaisesRegex(ValueError, "OLLAMA_MODEL"):
            Settings.from_env({})

    def test_invalid_configuration(self):
        for url in (
            "https://ollama.com",
            "file:///tmp/model",
            "http://localhost/api",
            "http://user:password@localhost",
            "http://localhost?x=1",
            "http://localhost:bad",
            "http://localhost#fragment",
            "",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                OllamaProvider(Settings("installed", url))
        with self.assertRaises(ValueError):
            Settings("  ")

    def test_generic_settings_override_legacy_ollama_settings(self):
        settings = Settings.from_env(
            {
                "MODEL_PROVIDER": "alternative",
                "MODEL_NAME": "chosen-model",
                "MODEL_BASE_URL": "https://example.invalid/v1",
                "OLLAMA_MODEL": "ignored",
                "OLLAMA_BASE_URL": "http://localhost:9999",
            }
        )
        self.assertEqual(settings.provider, "alternative")
        self.assertEqual(settings.model, "chosen-model")
        self.assertEqual(settings.base_url, "https://example.invalid/v1")

    def test_other_provider_does_not_inherit_ollama_configuration(self):
        with self.assertRaisesRegex(ValueError, "MODEL_NAME"):
            Settings.from_env({"MODEL_PROVIDER": "alternative", "OLLAMA_MODEL": "ignored"})
        settings = Settings.from_env({"MODEL_PROVIDER": "alternative", "MODEL_NAME": "other"})
        self.assertIsNone(settings.base_url)
