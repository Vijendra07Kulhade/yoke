"""Two local, read-only tool implementations and their definitions."""

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from yoke.security.guardrails import Guardrails
from yoke.security.policy import DEFAULT_MAX_ENTRIES, DEFAULT_MAX_FILE_BYTES, ToolPolicy
from yoke.tools.registry import ToolDefinition, ToolInputError, ToolParameter, ToolRegistry
from yoke.tools.workspace import WorkspaceFiles


def count_words(text: str) -> dict[str, int]:
    return {"word_count": len(text.split())}


def get_current_time(timezone: str) -> dict[str, str]:
    try:
        zone = UTC if timezone == "UTC" else ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ToolInputError(
            "Unknown or unavailable IANA time zone; try UTC or America/Los_Angeles."
        ) from exc
    return {"timezone": timezone, "datetime": datetime.now(zone).isoformat(timespec="seconds")}


def create_builtin_registry(
    *,
    workspace_root: Path | None = None,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    guard: Guardrails | None = None,
    extra_allowed_tools: frozenset[str] = frozenset(),
) -> ToolRegistry:
    allowed = {"count_words", "get_current_time"} | set(extra_allowed_tools)
    if workspace_root is not None:
        allowed.update({"read_file", "list_files"})
    policy = ToolPolicy(
        workspace_root,
        guard=guard,
        allowed_tools=frozenset(allowed),
        max_file_bytes=max_file_bytes,
        max_entries=max_entries,
    )
    registry = ToolRegistry(policy=policy)
    registry.register(
        ToolDefinition(
            "count_words",
            "Count whitespace-separated words; punctuation does not split words.",
            (ToolParameter("text", "Text to count; empty text returns zero."),),
        ),
        count_words,
    )
    registry.register(
        ToolDefinition(
            "get_current_time",
            "Return current time as ISO 8601 with the requested time-zone offset.",
            (ToolParameter("timezone", "IANA time zone, such as UTC or America/Los_Angeles."),),
        ),
        get_current_time,
    )
    if workspace_root is not None:
        files = WorkspaceFiles(policy)
        registry.register(
            ToolDefinition(
                "read_file",
                "Read bounded UTF-8 text inside the configured workspace; sensitive paths are denied.",
                (
                    ToolParameter("path", "Workspace-relative file path."),
                    ToolParameter(
                        "start_line",
                        "First line, numbered from 1.",
                        kind="integer",
                        required=False,
                        default=1,
                        minimum=1,
                        maximum=2**31 - 1,
                    ),
                    ToolParameter(
                        "max_lines",
                        "Maximum lines in this page.",
                        kind="integer",
                        required=False,
                        default=100,
                        minimum=1,
                        maximum=max(100, max_file_bytes),
                    ),
                ),
                access="read",
            ),
            files.read_file,
        )
        registry.register(
            ToolDefinition(
                "list_files",
                "List one bounded workspace directory; no recursion or outside access.",
                (ToolParameter("path", "Workspace-relative directory path; use . for the root."),),
                access="list",
            ),
            files.list_files,
        )
    return registry
