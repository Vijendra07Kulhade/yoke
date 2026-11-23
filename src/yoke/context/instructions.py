"""Load explicit-workspace project guidance through existing bounded read policy."""

from yoke.security.policy import PolicyDenied
from yoke.core.errors import HarnessError
from yoke.tools.workspace import WorkspaceFiles


class InstructionError(HarnessError):
    """Workspace guidance could not be safely loaded."""


def load_project_instructions(files: WorkspaceFiles) -> str | None:
    root = files.policy.root
    if root is None:
        raise InstructionError("Project instructions require a workspace root.")
    try:
        # Only probe the fixed optional name; the actual read uses bounded policy.
        (root / "AGENTS.md").lstat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise InstructionError("Cannot inspect workspace project instructions.") from exc
    try:
        content = files.read_document("AGENTS.md")["content"]
    except PolicyDenied as exc:
        raise InstructionError("Cannot load workspace AGENTS.md: " + str(exc)) from exc
    return content if content.strip() else None
