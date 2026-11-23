import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from yoke.context.instructions import InstructionError, load_project_instructions
from yoke.security.policy import ToolPolicy
from yoke.context.skills import SkillError, SkillRegistry
from yoke.tools.workspace import WorkspaceFiles


class SkillRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        self.files = WorkspaceFiles(ToolPolicy(self.root))
        self.registry = SkillRegistry(self.files)

    def skill(self, name="explain", description="Explain a repository", body="PRIVATE_SKILL_BODY"):
        directory = self.root / "skills" / name
        directory.mkdir(parents=True)
        (directory / "skill.json").write_text(
            json.dumps({"name": name, "description": description})
        )
        (directory / "SKILL.md").write_text(body)
        return directory

    def test_discovery_reads_metadata_without_loading_instruction_documents(self):
        self.skill("zeta")
        directory = self.skill("alpha")
        (directory / "SKILL.md").unlink()
        with patch.object(self.files, "read_file", wraps=self.files.read_file) as read:
            metadata = self.registry.discover()
        self.assertEqual([item.name for item in metadata], ["alpha", "zeta"])
        self.assertTrue(all(call.args[0].endswith("skill.json") for call in read.call_args_list))
        self.assertNotIn("PRIVATE_SKILL_BODY", str(metadata))

    def test_explicit_selection_loads_only_selected_body_in_requested_order(self):
        self.skill("alpha", body="Alpha steps")
        self.skill("zeta", body="Zeta steps")
        with patch.object(self.files, "read_file", wraps=self.files.read_file) as read:
            selected = self.registry.select(["zeta"])
        self.assertEqual(selected[0].metadata.name, "zeta")
        self.assertEqual(selected[0].instructions, "Zeta steps")
        self.assertNotIn("Alpha steps", str(selected))
        self.assertNotIn("skills/alpha/SKILL.md", [call.args[0] for call in read.call_args_list])

    def test_missing_directory_discovers_nothing_and_unknown_selection_fails(self):
        self.assertEqual(self.registry.discover(), ())
        self.assertEqual(self.registry.select([]), ())
        with self.assertRaises(SkillError):
            self.registry.select(["missing"])

    def test_missing_empty_and_outside_instruction_documents_fail(self):
        for kind in ("missing", "empty", "outside"):
            with self.subTest(kind=kind):
                directory = self.skill(kind)
                body = directory / "SKILL.md"
                body.unlink()
                if kind == "empty":
                    body.write_text("  ")
                elif kind == "outside":
                    outside = self.root.parent / "private.txt"
                    outside.write_text("PRIVATE_OUTSIDE")
                    body.symlink_to(outside)
                with self.assertRaises(SkillError) as caught:
                    self.registry.select([kind])
                self.assertNotIn("PRIVATE", str(caught.exception))

    def test_metadata_rejects_privilege_fields_and_invalid_names(self):
        directory = self.skill()
        for metadata in (
            {"name": "explain", "description": "Explain", "permissions": ["shell"]},
            {"name": "../outside", "description": "Explain"},
            {"name": "different", "description": "Explain"},
            {"name": "explain", "description": "bad\nmetadata"},
            {"name": "explain", "description": "x" * 241},
        ):
            (directory / "skill.json").write_text(json.dumps(metadata))
            with self.subTest(metadata=metadata), self.assertRaises(SkillError):
                self.registry.discover()

    def test_duplicate_selection_and_path_names_are_rejected(self):
        self.skill()
        for names in (["explain", "explain"], ["../explain"]):
            with self.subTest(names=names), self.assertRaises(SkillError):
                self.registry.select(names)

    def test_project_instructions_are_optional_and_workspace_scoped(self):
        self.assertIsNone(load_project_instructions(self.files))
        (self.root / "AGENTS.md").write_text("PRIVATE_PROJECT_BODY")
        self.assertEqual(load_project_instructions(self.files), "PRIVATE_PROJECT_BODY")
        (self.root / "AGENTS.md").unlink()
        outside = self.root.parent / "outside.md"
        outside.write_text("PRIVATE_OUTSIDE")
        (self.root / "AGENTS.md").symlink_to(outside)
        with self.assertRaises(InstructionError) as caught:
            load_project_instructions(self.files)
        self.assertNotIn("PRIVATE", str(caught.exception))

    def test_instruction_loading_obeys_the_existing_file_size_limit(self):
        self.skill(body="x" * 500)
        (self.root / "AGENTS.md").write_text("x" * 500)
        files = WorkspaceFiles(ToolPolicy(self.root, max_file_bytes=200))
        with self.assertRaises(InstructionError):
            load_project_instructions(files)
        with self.assertRaises(SkillError):
            SkillRegistry(files).select(["explain"])
