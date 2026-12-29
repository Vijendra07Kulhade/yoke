"""CLI argument definitions; defaults are resolved when a parser is built."""

import argparse
import os

from yoke.app.config import state_directory
from yoke.tools.options import add_workspace_options


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="yoke", description="Yoke: a local AI agent harness.")
    parser.add_argument(
        "command",
        nargs="?",
        default="start",
        help="start, list, resume ID, events ID, edit PATH, backup/restore/verify-backup ARCHIVE, ask/agent PROMPT, memory --help",
    )
    parser.add_argument(
        "argument",
        nargs="?",
        help="Session ID for resume, trace/session ID for events, or prompt for ask/agent",
    )
    parser.add_argument("--usage", action="store_true", help="Show reported token totals on stderr")
    parser.add_argument(
        "--tools", action="store_true", help="Explicitly enable read-only tools in start/resume"
    )
    parser.add_argument(
        "--trace", action="store_true", help="Save local structured execution events"
    )
    parser.add_argument(
        "--show-tool-output",
        action="store_true",
        help="Explicitly print full tool results on stderr (may include file contents)",
    )
    parser.add_argument(
        "--event-dir",
        default=state_directory("events"),
        help="Event directory (YOKE_EVENT_DIR or .yoke/events; legacy settings supported)",
    )
    parser.add_argument(
        "--request-timeout",
        type=float,
        help="Request socket timeout in seconds (default: MODEL_REQUEST_TIMEOUT or 120)",
    )
    parser.add_argument(
        "--max-response-bytes",
        type=int,
        help="Maximum HTTP body bytes (MODEL_MAX_RESPONSE_BYTES; default 4194304)",
    )
    parser.add_argument(
        "--run-timeout",
        type=float,
        help="Cooperative per-turn seconds (YOKE_RUN_TIMEOUT; default 300); does not forcibly interrupt handlers",
    )
    parser.add_argument(
        "--context-budget-chars",
        type=int,
        default=12000,
        help="Normalized JSON character budget (default: 12000; approximate tokens)",
    )
    parser.add_argument("--project-instructions", help="Optional user-level project guidance text")
    parser.add_argument(
        "--route",
        choices=("local", "enterprise"),
        help="Select local or enterprise; routing config defaults to local; resume keeps its provider/model",
    )
    parser.add_argument(
        "--routing-config", help="Trusted JSON local/enterprise model and capability configuration"
    )
    parser.add_argument(
        "--vault-root",
        help="Explicitly retrieve read-only Markdown knowledge from this single vault directory",
    )
    parser.add_argument(
        "--replacement-file",
        help="For edit: workspace-relative UTF-8 file containing proposed text",
    )
    parser.add_argument(
        "--allow-writes",
        action="store_true",
        help="For edit: permit applying a proposal after separate CLI approval (default: disabled)",
    )
    parser.add_argument("--backup-root", help="Explicit source root for a local backup")
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        help="Backup-relative file/directory; repeat for explicit scope",
    )
    parser.add_argument(
        "--exclude-secret",
        action="append",
        default=[],
        help="Additional backup-relative secret path/subtree to exclude",
    )
    parser.add_argument(
        "--quiesced",
        action="store_true",
        help="Confirm all source writers have been paused before backup",
    )
    parser.add_argument("--restore-dir", help="New, nonexistent directory for a validated restore")
    parser.add_argument(
        "--skill",
        action="append",
        default=[],
        metavar="NAME",
        help="Explicitly load a workspace skill; repeat to select several",
    )
    parser.add_argument(
        "--list-skills",
        action="store_true",
        help="List workspace skill metadata and exit without calling a model",
    )
    parser.add_argument(
        "--debug-context",
        action="store_true",
        help="Show context counts and selected skill metadata on stderr, without instruction bodies",
    )
    parser.add_argument(
        "--max-iterations", type=int, default=6, help="Maximum model calls for agent (default: 6)"
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=8,
        help="Maximum calls per agent tool batch (default: 8)",
    )
    parser.add_argument(
        "--session-dir",
        default=state_directory("sessions"),
        help="Session directory (YOKE_SESSION_DIR or .yoke/sessions; legacy settings supported)",
    )
    parser.add_argument(
        "--policy-file",
        default=os.environ.get("YOKE_POLICY_FILE"),
        help="Trusted operator policy JSON; remote access denied without a grant",
    )
    parser.add_argument(
        "--debug-policy", action="store_true", help="Print sanitized policy decisions to stderr"
    )
    parser.add_argument(
        "--mcp-config",
        help="Explicitly enable the bundled local MCP server using trusted JSON configuration",
    )
    add_workspace_options(parser)
    return parser
