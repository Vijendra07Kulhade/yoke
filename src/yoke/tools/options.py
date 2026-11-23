"""Shared workspace configuration for direct and model-directed tool entry points."""

import argparse
import os
from pathlib import Path

from yoke.security.guardrails import load_guardrails
from yoke.integrations.mcp.adapter import (
    LocalMCPConfig,
    LocalMCPClient,
    TOOL_NAME,
    register_project_tool,
)
from yoke.security.policy import DEFAULT_MAX_ENTRIES, DEFAULT_MAX_FILE_BYTES, ToolPolicy
from yoke.tools.builtin import create_builtin_registry
from yoke.tools.registry import ToolRegistry
from yoke.tools.workspace import WorkspaceFiles


def add_workspace_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--workspace-root",
        default=os.environ.get("YOKE_WORKSPACE_ROOT", os.environ.get("VK_HARNESS_WORKSPACE_ROOT")),
        help="Opt in to file tools under this root (or YOKE_WORKSPACE_ROOT)",
    )
    parser.add_argument(
        "--max-file-bytes",
        type=int,
        default=DEFAULT_MAX_FILE_BYTES,
        help="Maximum UTF-8 source-file bytes (default: 65536)",
    )
    parser.add_argument(
        "--max-entries",
        type=int,
        default=DEFAULT_MAX_ENTRIES,
        help="Maximum inspected directory entries (default: 100)",
    )


def registry_from_options(args: argparse.Namespace) -> ToolRegistry:
    if args.workspace_root is not None and not args.workspace_root.strip():
        raise ValueError("Workspace root must not be empty.")
    mcp_path = getattr(args, "mcp_config", None)
    config = LocalMCPConfig.load(Path(mcp_path)) if mcp_path is not None else None
    guard = getattr(args, "guard", None)
    if config is not None and guard is None:
        guard = load_guardrails()
    registry = create_builtin_registry(
        workspace_root=Path(args.workspace_root) if args.workspace_root is not None else None,
        max_file_bytes=args.max_file_bytes,
        max_entries=args.max_entries,
        guard=guard,
        extra_allowed_tools=frozenset({TOOL_NAME}) if config is not None else frozenset(),
    )
    if config is not None:
        assert guard is not None
        register_project_tool(registry, LocalMCPClient(config), guard)
    return registry


def workspace_files_from_options(args: argparse.Namespace) -> WorkspaceFiles | None:
    """Instruction reads share workspace path/size rules without registering tools."""
    if args.workspace_root is None:
        return None
    if not args.workspace_root.strip():
        raise ValueError("Workspace root must not be empty.")
    return WorkspaceFiles(
        ToolPolicy(
            Path(args.workspace_root),
            allowed_tools=frozenset({"read_file", "list_files"}),
            max_file_bytes=args.max_file_bytes,
            max_entries=args.max_entries,
            guard=getattr(args, "guard", None),
        )
    )
