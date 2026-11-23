"""A local, metadata-first skill format; skill text never registers executable tools."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from yoke.context.instructions import InstructionError
from yoke.security.policy import PolicyDenied
from yoke.tools.workspace import WorkspaceFiles

_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")


class SkillError(InstructionError):
    """Skill discovery or explicit selection failed."""


@dataclass(frozen=True)
class SkillMetadata:
    name: str
    description: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.fullmatch(self.name):
            raise ValueError("Skill names must use 1–64 lowercase letters, digits, or hyphens.")
        if (
            not isinstance(self.description, str)
            or not self.description.strip()
            or len(self.description) > 240
            or not self.description.isprintable()
        ):
            raise ValueError(
                "Skill descriptions must be nonempty printable text up to 240 characters."
            )

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "description": self.description}


@dataclass(frozen=True)
class LoadedSkill:
    metadata: SkillMetadata
    instructions: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.metadata, SkillMetadata):
            raise TypeError("A loaded skill requires validated metadata.")
        if not isinstance(self.instructions, str) or not self.instructions.strip():
            raise ValueError("Selected skill instructions must be nonempty text.")


class SkillRegistry:
    def __init__(self, files: WorkspaceFiles) -> None:
        self._files = files

    def discover(self) -> tuple[SkillMetadata, ...]:
        root = self._files.policy.root
        if root is None:
            raise SkillError("Skills require an explicitly configured workspace root.")
        try:
            (root / "skills").lstat()
        except FileNotFoundError:
            return ()
        except OSError as exc:
            raise SkillError("Cannot inspect the workspace skills directory.") from exc
        try:
            entries = self._files.list_files("skills")["entries"]
            metadata = []
            for entry in entries:
                if entry["type"] != "directory":
                    continue
                path = entry["path"]
                data = json.loads(self._files.read_document(f"{path}/skill.json")["content"])
                if not isinstance(data, dict) or set(data) != {"name", "description"}:
                    raise ValueError("Invalid skill metadata fields.")
                item = SkillMetadata(data["name"], data["description"])
                if path != f"skills/{item.name}":
                    raise ValueError("Skill name must match its directory.")
                metadata.append(item)
            return tuple(sorted(metadata, key=lambda item: item.name))
        except (PolicyDenied, ValueError, TypeError, RecursionError) as exc:
            raise SkillError(
                "Cannot discover skills: invalid, unavailable, or denied metadata."
            ) from exc

    def select(self, names: Sequence[str]) -> tuple[LoadedSkill, ...]:
        names = tuple(names)
        if any(not isinstance(name, str) or not _NAME.fullmatch(name) for name in names):
            raise SkillError("Invalid selected skill name.")
        if len(set(names)) != len(names):
            raise SkillError("Select each skill at most once.")
        if not names:
            return ()
        available = {item.name: item for item in self.discover()}
        if any(name not in available for name in names):
            raise SkillError(
                "Selected skill not found; use --list-skills to inspect available names."
            )
        selected = []
        try:
            for name in names:
                content = self._files.read_document(f"skills/{name}/SKILL.md")["content"]
                selected.append(LoadedSkill(available[name], content))
        except (PolicyDenied, ValueError) as exc:
            raise SkillError(
                "Cannot load selected skill instructions: missing, empty, or denied."
            ) from exc
        return tuple(selected)
