"""Private atomic JSON state and explicit single-writer coordination."""

import json
import os
import re
import stat
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from yoke.memory.models import MemoryError

_NAME = re.compile(r"[a-zA-Z0-9_-]{1,128}\Z")


def valid_name(value: str) -> str:
    if not _NAME.fullmatch(value):
        raise MemoryError("Invalid memory state identifier.")
    return value


class MemoryState:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().absolute()

    def _directory(self, group: str, *, create: bool) -> Path:
        valid_name(group)
        for directory in (self.root, self.root / group):
            if create:
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
                raise MemoryError("Memory state requires private regular directories.")
            if directory.exists() and directory.stat().st_mode & 0o077:
                raise MemoryError("Memory state directory must have mode 0700.")
        return self.root / group

    def path(self, group: str, name: str, *, create: bool = False) -> Path:
        return self._directory(group, create=create) / (valid_name(name) + ".json")

    def read(self, group: str, name: str) -> dict[str, Any] | None:
        path = self.path(group, name)
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        except OSError:
            raise MemoryError("Cannot safely read memory state.") from None
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 1048576:
                raise MemoryError("Memory state must be a private bounded regular file.")
            with os.fdopen(descriptor, "rb", closefd=False) as stream:
                raw = stream.read(1048577)
            if len(raw) > 1048576:
                raise MemoryError("Memory state exceeds its byte limit.")
            value = json.loads(raw)
            if (
                not isinstance(value, dict)
                or type(value.get("version")) is not int
                or value.get("version") != 1
            ):
                raise MemoryError("Unsupported memory state version.")
            return value
        except (ValueError, UnicodeError):
            raise MemoryError("Invalid memory state.") from None
        finally:
            os.close(descriptor)

    def write(self, group: str, name: str, value: Mapping[str, object]) -> None:
        path = self.path(group, name, create=True)
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise MemoryError("Refusing unsafe memory state target.")
        data = json.dumps({**value, "version": 1}, allow_nan=False).encode()
        if len(data) > 1048576:
            raise MemoryError("Memory state exceeds its byte limit.")
        descriptor, temporary = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    @contextmanager
    def writer(self, profile_id: str) -> Iterator[None]:
        path = self.path("locks", profile_id, create=True)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            raise MemoryError(
                "Memory writer lock exists. Inspect active writers and operation receipts "
                "before manually removing the stale lock."
            ) from None
        os.close(descriptor)
        try:
            yield
        finally:
            path.unlink()
