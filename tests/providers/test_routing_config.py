import json
import tempfile
import unittest
from pathlib import Path

from yoke.providers.routing_config import load_routes, resolve_routes


class RoutingConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "routes.json"
        self.value = {
            "local": {"provider": "ollama", "model": "local-model", "supports_tools": True},
            "enterprise": {
                "provider": "gateway",
                "model": "remote-model",
                "base_url": "https://gateway.example.invalid/v1",
                "supports_tools": False,
            },
        }
        self.path.write_text(json.dumps(self.value))

    def test_file_default_local_and_separate_endpoints_ignore_global_provider_selection(self):
        chosen, routes = resolve_routes(
            {"MODEL_PROVIDER": "gateway", "MODEL_BASE_URL": "https://other.example.invalid"},
            config_path=self.path,
        )
        self.assertEqual(chosen.name, "local")
        self.assertEqual(chosen.settings.base_url, "http://localhost:11434")
        self.assertEqual(
            routes["enterprise"].settings.base_url, "https://gateway.example.invalid/v1"
        )

    def test_unknown_fields_credentials_wrong_provider_and_invalid_capabilities_are_denied(self):
        for field, value in (
            ("api_key", "PRIVATE_KEY"),
            ("supports_tools", "yes"),
            ("max_context_characters", True),
            ("provider", "gateway"),
        ):
            config = {"local": {**self.value["local"], field: value}}
            self.path.write_text(json.dumps(config))
            with self.subTest(field=field), self.assertRaises(ValueError) as caught:
                load_routes(self.path, {})
            self.assertNotIn("PRIVATE_KEY", str(caught.exception))

    def test_legacy_explicit_provider_and_route_conflicts_and_missing_routes(self):
        selected, _ = resolve_routes({"MODEL_NAME": "installed"})
        self.assertEqual(selected.name, "local")
        selected, _ = resolve_routes({"MODEL_NAME": "remote", "MODEL_PROVIDER": "gateway"})
        self.assertEqual(selected.name, "enterprise")
        with self.assertRaises(ValueError):
            resolve_routes(
                {"MODEL_NAME": "installed", "MODEL_PROVIDER": "ollama"}, selection="enterprise"
            )
        self.path.write_text(json.dumps({"local": self.value["local"]}))
        with self.assertRaises(ValueError):
            resolve_routes({}, selection="enterprise", config_path=self.path)

    def test_symlink_and_oversized_configuration_are_refused(self):
        alias = self.path.parent / "alias.json"
        alias.symlink_to(self.path)
        with self.assertRaises(ValueError):
            load_routes(alias, {})
        self.path.write_bytes(b" " * 16385)
        with self.assertRaises(ValueError):
            load_routes(self.path, {})
