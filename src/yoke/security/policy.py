"""Application-level tool and workspace policy; not OS process isolation."""

from collections.abc import Mapping
from pathlib import Path
from yoke.security.guardrails import Guardrails, GuardrailDenied

DEFAULT_MAX_FILE_BYTES = 64 * 1024
DEFAULT_MAX_ENTRIES = 100
_PRIVATE_DIRECTORIES = frozenset(
    {".git", ".ssh", ".aws", ".codex", ".agents", ".yoke", ".vk_harness", ".venv"}
)
_PRIVATE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx"})


class PolicyDenied(Exception):
    """A safe denial returned through the same result path as other tool errors."""

    def __init__(self, message: str, *, code: str = "policy_denied") -> None:
        super().__init__(message)
        self.code = code


class ToolPolicy:
    """Check trusted tool metadata and untrusted arguments before dispatch.

    With no allowlist, explicitly registered compute tools are allowed. File access
    still requires an explicit workspace root. Built-in registries supply a fixed
    allowlist. A caller can provide a narrower allowlist but not a write access type.
    """

    def __init__(
        self,
        workspace_root: Path | None = None,
        *,
        allowed_tools: frozenset[str] | None = None,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        guard: Guardrails | None = None,
    ) -> None:
        if any(type(limit) is not int or limit < 1 for limit in (max_file_bytes, max_entries)):
            raise ValueError("File-byte and directory-entry limits must be positive integers.")
        self.guard = guard
        self.allowed_tools = None if allowed_tools is None else frozenset(allowed_tools)
        self.max_file_bytes = max_file_bytes
        self.max_entries = max_entries
        self.root: Path | None = None
        self.root_identity: tuple[int, int] | None = None
        if workspace_root is not None:
            try:
                root = workspace_root.expanduser().resolve(strict=True)
                if not root.is_dir() or _private_path(root):
                    raise ValueError("Workspace must be a non-sensitive directory.")
                info = root.stat()
            except (OSError, RuntimeError, ValueError) as exc:
                raise ValueError(
                    "Workspace root must be an existing, accessible, non-sensitive directory."
                ) from exc
            self.root = root
            self.root_identity = (info.st_dev, info.st_ino)

    def authorize(
        self, tool_name: str, access: str, arguments: Mapping[str, object]
    ) -> Path | None:
        self.authorize_tool(tool_name, access)
        if self.guard is not None:
            try:
                self.guard.check("tool", tool=tool_name)
                if access != "compute":
                    self.guard.check("read")
            except GuardrailDenied as exc:
                raise PolicyDenied(str(exc)) from None
        if access == "compute":
            return None
        target = self.resolve_path(arguments.get("path", ""))
        try:
            if access == "read" and not target.is_file():
                raise PolicyDenied("read_file requires a regular file.")
            if access == "list" and not target.is_dir():
                raise PolicyDenied("list_files requires a directory.")
        except OSError as exc:
            raise PolicyDenied("Requested path is unavailable.") from exc
        return target

    def authorize_tool(self, tool_name: str, access: str) -> None:
        """Check capability without touching historical file arguments."""
        if self.allowed_tools is not None and tool_name not in self.allowed_tools:
            raise PolicyDenied("Tool is not allowed by the configured policy.")
        if access == "compute":
            return
        if access not in {"read", "list"}:
            raise PolicyDenied(
                "This policy allows compute, file reads, and directory listing only."
            )
        if self.root is None:
            raise PolicyDenied("File tools require an explicitly configured workspace root.")

    def resolve_path(self, requested: object) -> Path:
        if self.root is None:
            raise PolicyDenied("File tools require an explicitly configured workspace root.")
        if not isinstance(requested, str) or not requested.strip():
            raise PolicyDenied("A nonempty workspace path is required.")
        try:
            candidate = Path(requested)
            if not candidate.is_absolute():
                candidate = self.root / candidate
            # Check both the supplied alias and the resolved target for private names.
            relative_alias = candidate.relative_to(self.root)
            if _private_path(relative_alias):
                raise PolicyDenied("Sensitive paths are not available to file tools.")
            target = candidate.resolve(strict=True)
            relative_target = target.relative_to(self.root)
        except (OSError, RuntimeError, ValueError) as exc:
            raise PolicyDenied("Path is outside the workspace or is unavailable.") from exc
        if _private_path(relative_target):
            raise PolicyDenied("Sensitive paths are not available to file tools.")
        return target


def _private_path(path: Path) -> bool:
    return any(
        part in _PRIVATE_DIRECTORIES
        or part in {".env", "id_rsa", "id_ed25519"}
        or part.startswith(".env.")
        or Path(part).suffix in _PRIVATE_SUFFIXES
        for part in (component.casefold() for component in path.parts)
    )
