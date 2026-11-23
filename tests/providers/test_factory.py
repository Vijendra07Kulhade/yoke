import unittest
from unittest.mock import MagicMock

from yoke.app.config import Settings
from yoke.providers.factory import create_provider
from yoke.providers.ollama import OllamaProvider


class FactoryTests(unittest.TestCase):
    def test_custom_factories_are_isolated(self):
        fake = MagicMock()
        settings = Settings("other", provider="alternative")
        factory = MagicMock(return_value=fake)
        self.assertIs(create_provider(settings, providers={"alternative": factory}), fake)
        factory.assert_called_once_with(settings)
        with self.assertRaisesRegex(ValueError, "Unsupported MODEL_PROVIDER"):
            create_provider(settings)

    def test_default_provider_is_ollama(self):
        self.assertIsInstance(create_provider(Settings("installed")), OllamaProvider)

    def test_unknown_provider_is_actionable(self):
        with self.assertRaisesRegex(ValueError, "Unsupported MODEL_PROVIDER"):
            create_provider(Settings("model", provider="unknown"))
