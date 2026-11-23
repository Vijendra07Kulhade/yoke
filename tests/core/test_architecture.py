"""Guard the package's dependency direction and public compatibility seam."""

import ast
import importlib
import unittest
from pathlib import Path


class ArchitectureTests(unittest.TestCase):
    def test_shared_contracts_keep_their_public_identity(self):
        canonical = importlib.import_module("yoke.core.contracts")
        legacy = importlib.import_module("yoke.contracts")
        provider = importlib.import_module("yoke.provider")
        self.assertIs(legacy.ModelRequest, canonical.ModelRequest)
        self.assertIs(provider.ModelResponse, canonical.ModelResponse)
        errors = importlib.import_module("yoke.core.errors")
        self.assertIs(importlib.import_module("yoke.errors").HarnessError, errors.HarnessError)

    def test_core_depends_only_on_core_and_standard_library(self):
        core = Path(importlib.import_module("yoke.core").__file__).parent
        for path in core.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if (
                    isinstance(node, ast.ImportFrom)
                    and node.module
                    and node.module.startswith("yoke.")
                ):
                    self.assertTrue(node.module.startswith("yoke.core."), (path.name, node.module))

    def test_task_records_do_not_import_services_or_storage(self):
        records = importlib.import_module("yoke.tasks.models")
        for node in ast.walk(ast.parse(Path(records.__file__).read_text())):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("yoke."):
                self.assertTrue(node.module.startswith("yoke.core."), node.module)

    def test_implementation_uses_canonical_imports(self):
        source = Path(importlib.import_module("yoke").__file__).parent
        compatibility = {"yoke.provider", "yoke.contracts", "yoke.errors", "yoke.cli", "yoke.agent"}
        for path in source.rglob("*.py"):
            if path.parent == source:
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn(node.module, compatibility, str(path.relative_to(source)))

    def test_session_storage_does_not_load_task_execution(self):
        import subprocess
        import sys

        code = 'import sys; import yoke.storage.sessions; assert "yoke.tasks.service" not in sys.modules'
        result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
