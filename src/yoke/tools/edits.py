"""Existing-text edit proposals and trusted host approval; never a model write tool."""

import difflib
import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from yoke.core.errors import HarnessError
from yoke.observability.events import EventRecorder
from yoke.security.guardrails import GuardrailDenied, load_guardrails
from yoke.security.policy import PolicyDenied, ToolPolicy
from yoke.tools.workspace import WorkspaceFiles


class EditError(HarnessError):
    code = "edit_denied"


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        info.st_mode,
        info.st_nlink,
    )


def _visible(text: str) -> str:
    """Prevent note text from supplying terminal control sequences in a preview."""
    return "".join(
        char if char in "\n\t" or char.isprintable() else char.encode("unicode_escape").decode()
        for char in text
    )


def _diff(path: str, before: str, after: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile="a/" + path,
        tofile="b/" + path,
    )
    return "".join(
        _visible(line)
        if line.endswith("\n")
        else _visible(line) + "\n\\ No newline at end of file\n"
        for line in lines
    )


@dataclass(frozen=True)
class EditProposal:
    id: str
    path: str
    replacement: str
    diff: str
    original_digest: str
    original_identity: tuple[int, ...]
    parent_identity: tuple[int, int]


class WorkspaceEdits:
    def __init__(
        self, policy: ToolPolicy, trace: EventRecorder, *, allow_writes: bool = False
    ) -> None:
        if policy.root is None or type(allow_writes) is not bool:
            raise ValueError("Edits require a workspace and boolean write policy.")
        self.files = WorkspaceFiles(policy)
        self.guard = policy.guard if policy.guard is not None else load_guardrails()
        self.trace = trace
        self.allow_writes = allow_writes
        self._pending: dict[str, EditProposal] = {}

    def _target(self, path: str) -> Path:
        relative = Path(path)
        if (
            not path
            or relative.is_absolute()
            or ".." in relative.parts
            or any(not char.isprintable() for char in path)
        ):
            raise EditError("Edit paths must be relative, printable, and contain no traversal.")
        # Validate sensitive names and the resolved boundary, but open the original
        # spelling below so an in-workspace symlink cannot disappear via resolve().
        self.files.policy.authorize("read_file", "read", {"path": path})
        self.guard.check("read")
        if self.guard.inspect(path, "input") != path:
            raise EditError("Edit paths requiring redaction are denied.")
        assert self.files.policy.root is not None
        return self.files.policy.root / relative

    def _read(self, parent: int, name: str) -> tuple[str, os.stat_result]:
        descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(descriptor, "rb") as handle:
            before = os.fstat(handle.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_mode & 0o7000:
                raise EditError(
                    "Edits require regular, single-link files without special mode bits."
                )
            data = handle.read(self.files.policy.max_file_bytes + 1)
            after = os.fstat(handle.fileno())
        if len(data) > self.files.policy.max_file_bytes:
            raise EditError("Edit source exceeds the configured byte limit.")
        if _identity(before) != _identity(after):
            raise EditError("Edit target changed while reading.", code="edit_conflict")
        text = data.decode("utf-8")
        self._inspect(text, "tool_result")
        return text, after

    def _inspect(self, text: str, action: str) -> None:
        if "\0" in text or len(text.encode("utf-8")) > self.files.policy.max_file_bytes:
            raise EditError("Edits require bounded UTF-8 text without NUL bytes.")
        if self.guard.inspect(text, action) != text:
            raise EditError("Edits requiring content redaction are denied.")

    def propose(self, path: str, replacement: str) -> EditProposal:
        identifier = uuid4().hex
        try:
            target = self._target(path)
            self._inspect(replacement, "input")
            with self.files._open(target.parent, directory=True) as parent:
                original, info = self._read(parent, target.name)
                parent_info = os.fstat(parent)
            if original == replacement:
                raise EditError("The proposal makes no text change.")
            proposal = EditProposal(
                identifier,
                path,
                replacement,
                _diff(path, original, replacement),
                hashlib.sha256(original.encode("utf-8")).hexdigest(),
                _identity(info),
                (parent_info.st_dev, parent_info.st_ino),
            )
            self.trace.edit_event("edit_proposed", identifier)
            self._pending[identifier] = proposal
            return proposal
        except (OSError, UnicodeError, PolicyDenied, GuardrailDenied, EditError) as exc:
            code = exc.code if isinstance(exc, EditError) else "edit_denied"
            self.trace.edit_event("edit_failed", identifier, error_code=code)
            raise EditError("Cannot safely propose this workspace edit.", code=code) from None

    def decide(self, proposal: EditProposal, *, approved: bool = False) -> bool:
        """Call only from a trusted host control path after displaying this proposal."""
        try:
            if self._pending.get(proposal.id) is not proposal or type(approved) is not bool:
                raise EditError("Approval requires the original pending proposal and a boolean.")
            del self._pending[proposal.id]
            if not approved:
                self.trace.edit_event("edit_rejected", proposal.id)
                return False
            if not self.allow_writes:
                raise EditError("Workspace writes are disabled by policy.")
            self.trace.edit_event("edit_approved", proposal.id)
            target = self._target(proposal.path)
            self._inspect(proposal.replacement, "input")
            with self.files._open(target.parent, directory=True) as parent:
                info = os.fstat(parent)
                if (info.st_dev, info.st_ino) != proposal.parent_identity:
                    raise EditError("Edit parent changed since preview.", code="edit_conflict")
                self._verify(parent, target.name, proposal)
                self._atomic(parent, target, proposal)
        except (OSError, UnicodeError, PolicyDenied, GuardrailDenied, EditError) as exc:
            code = exc.code if isinstance(exc, EditError) else "edit_denied"
            message = (
                "Edit may have been applied; inspect the file before taking further action."
                if code == "edit_outcome_unknown"
                else "Workspace edit was not applied."
            )
            try:
                self.trace.edit_event("edit_failed", proposal.id, error_code=code)
            except Exception:
                if code == "edit_outcome_unknown":
                    raise EditError(message, code=code) from None
                raise
            raise EditError(message, code=code) from None
        try:
            self.trace.edit_event("edit_applied", proposal.id)
        except Exception:
            raise EditError(
                "File was replaced but its application audit could not be recorded; inspect it.",
                code="edit_outcome_unknown",
            ) from None
        return True

    def _verify(self, parent: int, name: str, proposal: EditProposal) -> None:
        text, info = self._read(parent, name)
        if (
            _identity(info) != proposal.original_identity
            or hashlib.sha256(text.encode("utf-8")).hexdigest() != proposal.original_digest
        ):
            raise EditError("Edit target changed since preview.", code="edit_conflict")

    def _atomic(self, parent: int, target: Path, proposal: EditProposal) -> None:
        temporary = ".yoke-edit-" + uuid4().hex + ".tmp"
        created = False
        replaced = False
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent,
            )
            created = True
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(proposal.replacement.encode("utf-8"))
                handle.flush()
                os.fchmod(handle.fileno(), proposal.original_identity[5] & 0o777)
                os.fsync(handle.fileno())
            # Repeat the preconditions after staging and as close to replacement as
            # possible. This is still not an OS compare-and-swap or a directory lock.
            self._target(proposal.path)
            with self.files._open(target.parent, directory=True) as current_parent:
                info = os.fstat(current_parent)
                if (info.st_dev, info.st_ino) != proposal.parent_identity:
                    raise EditError("Edit parent changed before application.", code="edit_conflict")
            self._verify(parent, target.name, proposal)
            os.replace(temporary, target.name, src_dir_fd=parent, dst_dir_fd=parent)
            replaced = True
            os.fsync(parent)
        except OSError:
            raise EditError(
                "Workspace replacement failed.",
                code="edit_outcome_unknown" if replaced else "edit_failed",
            ) from None
        finally:
            if created and not replaced:
                try:
                    os.unlink(temporary, dir_fd=parent)
                except OSError:
                    pass  # Best-effort cleanup; the target has not been replaced.
