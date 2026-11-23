"""Direct tool demonstrations; no provider configuration or model calls."""

import argparse
import json

from yoke.tools.options import add_workspace_options, registry_from_options
from yoke.tools.registry import ToolError, ToolResult


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="List and execute explicitly registered local tools."
    )
    add_workspace_options(parser)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List tool definitions and input schemas")
    run = commands.add_parser("run", help="Execute a tool without a model")
    run.add_argument("tool", help="Registered tool name")
    run.add_argument("arguments", help="JSON object of tool arguments")
    args = parser.parse_args(argv)
    try:
        registry = registry_from_options(args)
    except ValueError as exc:
        result = ToolResult("registry", False, error=ToolError("invalid_configuration", str(exc)))
        print(json.dumps(result.to_dict(), indent=2))
        return 1
    if args.command == "list":
        print(json.dumps(registry.schemas(), indent=2))
        return 0
    try:
        arguments = json.loads(args.arguments)
    except (ValueError, RecursionError):
        result = ToolResult(
            args.tool if args.tool.strip() else "unregistered",
            False,
            error=ToolError("invalid_arguments", "Arguments must be valid JSON."),
        )
    else:
        result = registry.execute(args.tool, arguments)
    print(json.dumps(result.to_dict(), indent=2, allow_nan=False))
    return 0 if result.success else 1
