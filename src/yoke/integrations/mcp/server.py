"""Bundled read-only MCP example: static synthetic information, no file/network reads."""

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

server = MCPServer("Yoke tutorial project information")
_INFO = {
    "overview": "Yoke is a Python AI agent harness. This is static synthetic tutorial data.",
    "architecture": "A provider-neutral runner dispatches validated tool calls through a registry and policy.",
    "privacy": "Source permission remains necessary even when a detector finds no sensitive pattern.",
}


@server.tool(
    annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
)
def lookup_project_info(topic: str) -> str:
    """Look up a static tutorial topic: overview, architecture, or privacy."""
    if topic not in _INFO:
        raise ValueError("Unknown tutorial topic.")
    return _INFO[topic]


if __name__ == "__main__":
    server.run(transport="stdio")
