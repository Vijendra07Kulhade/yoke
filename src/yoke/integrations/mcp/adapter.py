"""Opt-in MCP adapter for one bundled, read-only local stdio server."""

import asyncio
import json
import logging
import os
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from yoke.core.contracts import ToolDefinition, ToolParameter
from yoke.core.errors import ExecutionError
from yoke.security.guardrails import Guardrails, GuardrailDenied
from yoke.security.policy import PolicyDenied
from yoke.runtime.limits import validate_timeout
from yoke.tools.registry import ToolCallError, ToolRegistry

TOOL_NAME = "mcp_project_lookup_project_info"
_MAX_BYTES = 65536
_MESSAGES = {
    "mcp_timeout": "Local MCP operation timed out; no retry was made.",
    "mcp_unavailable": "Local MCP server is unavailable.",
    "mcp_response": "Local MCP server returned an unsupported or malformed response.",
    "mcp_tool_error": "Local MCP tool reported an error.",
    "mcp_dependency": "Install the Yoke MCP extra to enable the local client.",
}


class MCPAdapterError(ExecutionError):
    def __init__(self, code: str) -> None:
        code = code if code in _MESSAGES else "mcp_unavailable"
        super().__init__(_MESSAGES[code], code=code)


@dataclass(frozen=True)
class LocalMCPConfig:
    server: str = "project"
    connect_timeout: float = 5
    call_timeout: float = 5

    def __post_init__(self) -> None:
        if self.server != "project":
            raise ValueError("Only the bundled project MCP server is supported.")
        validate_timeout(self.connect_timeout)
        validate_timeout(self.call_timeout)

    @classmethod
    def load(cls, path: Path) -> "LocalMCPConfig":
        try:
            if path.is_symlink() or path.stat().st_size > 4096:
                raise ValueError()
            value = json.loads(path.read_text())
            if not isinstance(value, dict) or set(value) - {
                "server",
                "connect_timeout",
                "call_timeout",
            }:
                raise ValueError()
            return cls(**value)
        except Exception:
            raise ValueError("Invalid local MCP configuration.") from None


class MCPClient(Protocol):
    def discover(self) -> object: ...
    def call(self, name: str, arguments: dict[str, str]) -> object: ...


def _failure_code(error: BaseException) -> str:
    if isinstance(error, MCPAdapterError):
        return error.code
    if isinstance(error, TimeoutError):
        return "mcp_timeout"
    if isinstance(error, ValueError):
        return "mcp_response"
    if isinstance(error, BaseExceptionGroup):
        codes = [_failure_code(item) for item in error.exceptions]
        return next((code for code in codes if code != "mcp_unavailable"), "mcp_unavailable")
    return "mcp_unavailable"


class LocalMCPClient:
    """One short-lived SDK session per operation; no worker threads or retained process.

    The sync harness owns this adapter. Async applications must call it off their loop.
    """

    def __init__(self, config: LocalMCPConfig) -> None:
        self.config = config

    def discover(self) -> object:
        return self._run(None, {})

    def call(self, name: str, arguments: dict[str, str]) -> object:
        if name != "lookup_project_info":
            raise MCPAdapterError("mcp_response")
        return self._run(name, arguments)

    def _run(self, name: str | None, arguments: dict[str, str]) -> object:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise MCPAdapterError("mcp_unavailable")
        try:
            return asyncio.run(self._exchange(name, arguments))
        except MCPAdapterError:
            raise
        except Exception as exc:
            raise MCPAdapterError(_failure_code(exc)) from None

    async def _exchange(self, name: str | None, arguments: dict[str, str]) -> object:
        try:
            from mcp import Client, StdioServerParameters, stdio_client
        except ImportError:
            raise MCPAdapterError("mcp_dependency") from None
        # Isolated Python avoids workspace/PYTHONPATH imports. The installed yoke
        # package contains the only server this lesson permits the host to launch.
        parameters = StdioServerParameters(
            command=sys.executable, args=["-I", "-m", "yoke.integrations.mcp.server"], env={}
        )
        # Never print child stderr or SDK parser diagnostics containing untrusted data.
        parser_log = logging.getLogger("mcp.client.stdio")
        previous_disabled = parser_log.disabled
        parser_log.disabled = True
        try:
            with open(os.devnull, "w") as errors:
                async with AsyncExitStack() as stack:
                    async with asyncio.timeout(self.config.connect_timeout):
                        client = await stack.enter_async_context(
                            Client(
                                stdio_client(parameters, errlog=errors),
                                read_timeout_seconds=None,
                                cache=None,
                            )
                        )
                    async with asyncio.timeout(self.config.call_timeout):
                        if name is None:
                            result = await client.list_tools()
                            if result.next_cursor is not None or len(result.tools) > 16:
                                raise MCPAdapterError("mcp_response")
                            payload: object = [
                                tool.model_dump(by_alias=True) for tool in result.tools
                            ]
                        else:
                            response = await client.call_tool(name, arguments)
                            payload = response.model_dump(by_alias=True)
                        if len(json.dumps(payload).encode()) > _MAX_BYTES:
                            raise MCPAdapterError("mcp_response")
                        return payload
        finally:
            parser_log.disabled = previous_disabled


def _validate_discovery(value: object) -> None:
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], dict):
        raise MCPAdapterError("mcp_response")
    tool = value[0]
    schema = tool.get("inputSchema")
    if tool.get("name") != "lookup_project_info" or not isinstance(schema, dict):
        raise MCPAdapterError("mcp_response")
    properties = schema.get("properties")
    if (
        schema.get("type") != "object"
        or schema.get("required") != ["topic"]
        or not isinstance(properties, dict)
        or set(properties) != {"topic"}
        or not isinstance(properties["topic"], dict)
        or properties["topic"].get("type") != "string"
    ):
        raise MCPAdapterError("mcp_response")


def _result(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or len(json.dumps(value).encode()) > _MAX_BYTES:
        raise MCPAdapterError("mcp_response")
    if value.get("isError", False) is not False:
        raise MCPAdapterError("mcp_tool_error")
    blocks = value.get("content")
    if not isinstance(blocks, list) or not blocks or len(blocks) > 16:
        raise MCPAdapterError("mcp_response")
    text = []
    for block in blocks:
        if (
            not isinstance(block, dict)
            or block.get("type") != "text"
            or not isinstance(block.get("text"), str)
        ):
            raise MCPAdapterError("mcp_response")
        text.append(block["text"])
    return {"text": "\n".join(text)}


def register_project_tool(registry: ToolRegistry, client: MCPClient, guard: Guardrails) -> None:
    # Source access is checked before discovery; discovery grants no tool permission.
    guard.check("read")
    _validate_discovery(client.discover())
    # Use trusted metadata; server descriptions/annotations never grant permissions
    # or introduce instructions, arbitrary names, schemas, or write capabilities.
    definition = ToolDefinition(
        TOOL_NAME,
        "Look up static tutorial project information. Topics: overview, architecture, privacy.",
        (ToolParameter("topic", "Project information topic."),),
    )

    def invoke(topic: str) -> object:
        try:
            guard.check("tool", tool=TOOL_NAME)
            guard.check("read")
            inspected = guard.inspect(topic, "input")
            assert isinstance(inspected, str)
            result = _result(client.call("lookup_project_info", {"topic": inspected}))
            return guard.inspect(result, "tool_result")
        except GuardrailDenied as exc:
            raise PolicyDenied(str(exc)) from None
        except MCPAdapterError as exc:
            raise ToolCallError(exc.code, str(exc)) from None

    registry.register(definition, invoke)
