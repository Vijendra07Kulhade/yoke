"""Explicit backup scope and bounded source access, including private harness state.

This trusted maintenance reader intentionally does not use the model file-tool
allowlist: sessions/events are legitimate backup sources. It still reuses guarded
descriptor walking, and excludes credential paths before reading their contents.
"""

import os
import stat
from dataclasses import dataclass
from itertools import islice
from pathlib import Path, PurePosixPath

from yoke.core.errors import BackupError
from yoke.security.policy import ToolPolicy
from yoke.tools.workspace import WorkspaceFiles

MAX_FILES = 1000
MAX_ENTRIES = 5000
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
SECRET_NAMES = frozenset(
    {
        ".git",
        ".ssh",
        ".aws",
        ".codex",
        ".agents",
        ".venv",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".beads",
        "secrets",
        "credentials",
        "credentials.json",
        "secrets.json",
        "tokens.json",
        "auth.json",
        "id_rsa",
        "id_ed25519",
        ".netrc",
        ".npmrc",
        ".pypirc",
    }
)
SECRET_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx", ".kdbx"})


def safe_relative(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or "\\" in value
        or ":" in value
        or not value.isprintable()
    ):
        raise BackupError("Backup paths must be canonical relative POSIX paths.")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != value or value == ".":
        raise BackupError("Backup paths must be canonical relative POSIX paths.")
    return value


def excluded(path: str, extras: tuple[str, ...]) -> bool:
    parts = PurePosixPath(path).parts
    return any(
        part.casefold() in SECRET_NAMES
        or part.casefold().startswith(".env")
        or part.casefold().startswith(".yoke-edit-")
        or PurePosixPath(part.casefold()).suffix in SECRET_SUFFIXES
        for part in parts
    ) or any(
        path.casefold() == name.casefold() or path.casefold().startswith(name.casefold() + "/")
        for name in extras
    )


def signature(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        info.st_mode,
        info.st_nlink,
    )


@dataclass(frozen=True)
class Inventory:
    files: dict[str, tuple[int, ...]]
    directories: dict[str, tuple[int, ...]]
    skipped: list[dict[str, str]]


class BackupSource:
    def __init__(self, root: Path) -> None:
        self.files = WorkspaceFiles(ToolPolicy(root))
        assert self.files.policy.root is not None
        self.root = self.files.policy.root

    def collect(self, includes: tuple[str, ...], extras: tuple[str, ...]) -> Inventory:
        files: dict[str, tuple[int, ...]] = {}
        directories: dict[str, tuple[int, ...]] = {}
        skipped: dict[str, str] = {}
        pending = list(includes)
        seen: set[str] = set()
        count = 0
        with self.files._open(self.root, directory=True) as descriptor:
            directories["."] = signature(os.fstat(descriptor))
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            count += 1
            if count > MAX_ENTRIES:
                raise BackupError("Backup exceeds the directory-entry limit.")
            if excluded(name, extras):
                skipped[name] = "secret_or_operational_exclusion"
                continue
            target = self.root / name
            with self.files._open(target.parent, directory=True) as parent:
                info = os.stat(target.name, dir_fd=parent, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                with self.files._open(target, directory=True) as descriptor:
                    directories[name] = signature(os.fstat(descriptor))
                    with os.scandir(descriptor) as iterator:
                        entries = list(islice(iterator, MAX_ENTRIES + 1))
                    if len(entries) > MAX_ENTRIES:
                        raise BackupError("Backup exceeds the directory-entry limit.")
                    if count + len(pending) + len(entries) > MAX_ENTRIES:
                        raise BackupError("Backup exceeds the aggregate directory-entry limit.")
                    pending.extend(safe_relative(name + "/" + entry.name) for entry in entries)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                if info.st_size > MAX_FILE_BYTES or len(files) >= MAX_FILES:
                    raise BackupError("Backup exceeds the file-count or file-size limit.")
                files[name] = signature(info)
            else:
                skipped[name] = "symlink_hardlink_or_special_file"
        return Inventory(
            dict(sorted(files.items())),
            dict(sorted(directories.items())),
            [{"path": path, "reason": reason} for path, reason in sorted(skipped.items())],
        )

    def read(self, name: str, expected: tuple[int, ...]) -> bytes:
        with self.files._open(self.root / name, directory=False) as descriptor:
            before = os.fstat(descriptor)
            if signature(before) != expected or not stat.S_ISREG(before.st_mode):
                raise BackupError("Backup source changed; pause writers and try again.")
            with os.fdopen(os.dup(descriptor), "rb") as handle:
                data = handle.read(MAX_FILE_BYTES + 1)
            after = os.fstat(descriptor)
        if (
            len(data) > MAX_FILE_BYTES
            or signature(after) != expected
            or len(data) != before.st_size
        ):
            raise BackupError("Backup source changed or exceeds the byte limit.")
        return data
