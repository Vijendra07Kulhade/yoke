"""Bounded, read-only file operations beneath a selected workspace."""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from typing import TypedDict

from yoke.security.policy import PolicyDenied, ToolPolicy


class FileRead(TypedDict):
    path: str
    content: str
    bytes: int


class FilePage(FileRead):
    start_line: int
    end_line: int | None
    eof: bool
    truncated: bool
    next_line: int | None


class FileEntry(TypedDict):
    path: str
    type: str


class FileListing(TypedDict):
    path: str
    entries: list[FileEntry]


class WorkspaceFiles:
    def __init__(self, policy: ToolPolicy) -> None:
        self.policy = policy

    def read_file(self, path: str, start_line: int = 1, max_lines: int = 100) -> FilePage:
        if (
            type(start_line) is not int
            or start_line < 1
            or type(max_lines) is not int
            or max_lines < 1
        ):
            raise PolicyDenied("Line ranges must be positive integers.", code="invalid_arguments")
        whole = self.read_document(path)
        lines = whole["content"].splitlines(keepends=True)
        selected = lines[start_line - 1 : start_line - 1 + max_lines]
        eof = start_line - 1 + len(selected) >= len(lines)
        return {
            "path": whole["path"],
            "content": "".join(selected),
            "bytes": whole["bytes"],
            "start_line": start_line,
            "end_line": start_line + len(selected) - 1 if selected else None,
            "eof": eof,
            "truncated": not eof,
            "next_line": None if eof else start_line + len(selected),
        }

    def read_document(self, path: str) -> FileRead:
        """Read a whole bounded document for trusted instruction/metadata loaders."""
        target = self.policy.authorize("read_file", "read", {"path": path})
        if target is None:
            raise PolicyDenied("Workspace file access was not authorized.")
        with self._open(target, directory=False) as descriptor:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                raise PolicyDenied("Only regular files may be read.")
            if info.st_size > self.policy.max_file_bytes:
                raise PolicyDenied("File exceeds the configured byte limit.", code="limit_exceeded")
            with os.fdopen(os.dup(descriptor), "rb") as handle:
                data = handle.read(self.policy.max_file_bytes + 1)
            if len(data) > self.policy.max_file_bytes:
                raise PolicyDenied("File exceeds the configured byte limit.", code="limit_exceeded")
        try:
            content = data.decode("utf-8")
        except UnicodeError as exc:
            raise PolicyDenied("read_file supports UTF-8 text only.") from exc
        if "\x00" in content:
            raise PolicyDenied("read_file does not return text containing NUL bytes.")
        if self.policy.guard is not None:
            checked = self.policy.guard.inspect(content, "tool_result")
            assert isinstance(checked, str)
            content = checked
        return {"path": self._relative(target), "content": content, "bytes": len(data)}

    def list_files(self, path: str) -> FileListing:
        target = self.policy.authorize("list_files", "list", {"path": path})
        if target is None:
            raise PolicyDenied("Workspace directory access was not authorized.")
        result: list[FileEntry] = []
        with self._open(target, directory=True) as descriptor, os.scandir(descriptor) as iterator:
            entries = list(islice(iterator, self.policy.max_entries + 1))
            if len(entries) > self.policy.max_entries:
                raise PolicyDenied(
                    "Directory exceeds the configured entry limit.", code="limit_exceeded"
                )
            for entry in sorted(entries, key=lambda item: item.name):
                relative = self._relative(target / entry.name)
                try:
                    self.policy.resolve_path(relative)
                except PolicyDenied:
                    continue
                if entry.is_symlink():
                    kind = "symlink"
                elif entry.is_dir(follow_symlinks=False):
                    kind = "directory"
                elif entry.is_file(follow_symlinks=False):
                    kind = "file"
                else:
                    continue
                result.append({"path": relative, "type": kind})
        return {"path": self._relative(target), "entries": result}

    def _relative(self, target: Path) -> str:
        if self.policy.root is None:
            raise PolicyDenied("A workspace root is required.")
        return target.relative_to(self.policy.root).as_posix()

    @contextmanager
    def _open(self, target: Path, *, directory: bool) -> Iterator[int]:
        """Walk canonical relative components via descriptors, refusing symlink swaps.

        This reduces check/open races on POSIX; it does not isolate the process,
        detect hard-link provenance, or freeze file contents against concurrent edits.
        """
        if (
            self.policy.root is None
            or self.policy.root_identity is None
            or os.open not in os.supports_dir_fd
            or os.scandir not in os.supports_fd
            or not hasattr(os, "O_NOFOLLOW")
            or not hasattr(os, "O_DIRECTORY")
        ):
            raise PolicyDenied(
                "Descriptor-relative workspace access is unavailable on this platform."
            )
        descriptors = []
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            descriptor = os.open(self.policy.root, flags | os.O_DIRECTORY)
            descriptors.append(descriptor)
            info = os.fstat(descriptor)
            if (info.st_dev, info.st_ino) != self.policy.root_identity:
                raise PolicyDenied("Workspace root changed during access.")
            parts = target.relative_to(self.policy.root).parts
            for index, part in enumerate(parts):
                is_directory = index < len(parts) - 1 or directory
                descriptor = os.open(
                    part, flags | (os.O_DIRECTORY if is_directory else 0), dir_fd=descriptor
                )
                descriptors.append(descriptor)
            yield descriptor
        except (OSError, NotImplementedError) as exc:
            raise PolicyDenied(
                "File access was denied or the workspace changed during access."
            ) from exc
        finally:
            for descriptor in reversed(descriptors):
                os.close(descriptor)
