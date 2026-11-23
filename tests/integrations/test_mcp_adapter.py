import unittest
from unittest.mock import Mock

from yoke.integrations.mcp.adapter import (
    LocalMCPConfig,
    LocalMCPClient,
    register_project_tool,
    MCPAdapterError,
    TOOL_NAME,
)
from yoke.security.guardrails import Guardrails, LocalPolicy, DemoInspector, MemoryAuditSink
from yoke.security.policy import ToolPolicy
from yoke.tools.registry import ToolRegistry


def descriptor():
    return {
        "name": "lookup_project_info",
        "inputSchema": {
            "type": "object",
            "properties": {"topic": {"type": "string"}},
            "required": ["topic"],
        },
    }


class MCPAdapterTests(unittest.TestCase):
    def registry(self, *, allowed=True, client=None):
        guard = Guardrails(
            LocalPolicy(tools=frozenset({TOOL_NAME}) if allowed else frozenset()),
            DemoInspector(),
            MemoryAuditSink(),
        )
        registry = ToolRegistry(
            policy=ToolPolicy(allowed_tools=frozenset({TOOL_NAME}), guard=guard)
        )
        client = client or Mock()
        client.discover.return_value = [descriptor()]
        client.call.return_value = {
            "content": [{"type": "text", "text": "Synthetic Yoke information"}],
            "isError": False,
        }
        register_project_tool(registry, client, guard)
        return registry, client, guard

    def test_discovery_registers_namespaced_tool_and_valid_invocation(self):
        registry, client, _ = self.registry()
        self.assertEqual([item.name for item in registry.definitions()], [TOOL_NAME])
        result = registry.execute(TOOL_NAME, {"topic": "overview"})
        self.assertTrue(result.success)
        self.assertEqual(result.data, {"text": "Synthetic Yoke information"})
        client.call.assert_called_once_with("lookup_project_info", {"topic": "overview"})

    def test_unknown_tool_and_policy_denial_do_not_invoke(self):
        registry, client, _ = self.registry(allowed=False)
        self.assertFalse(registry.execute("lookup_project_info", {"topic": "overview"}).success)
        self.assertFalse(registry.execute(TOOL_NAME, {"topic": "overview"}).success)
        client.call.assert_not_called()

    def test_malformed_discovery_does_not_partially_register(self):
        for tools in (
            [],
            [descriptor(), descriptor()],
            [{"name": "lookup_project_info", "inputSchema": {"type": "array"}}],
        ):
            client = Mock()
            client.discover.return_value = tools
            registry = ToolRegistry()
            guard = Guardrails(LocalPolicy(), DemoInspector(), MemoryAuditSink())
            with self.assertRaises(MCPAdapterError):
                register_project_tool(registry, client, guard)
            self.assertEqual(registry.definitions(), ())

    def test_bad_results_and_server_errors_are_sanitized(self):
        for response in (
            {},
            {"content": [{"type": "image", "data": "private"}]},
            {"content": [], "isError": True},
        ):
            registry, client, _ = self.registry()
            client.call.return_value = response
            result = registry.execute(TOOL_NAME, {"topic": "overview"})
            self.assertFalse(result.success)
            self.assertNotIn("private", str(result))

    def test_timeout_and_unavailable_have_distinct_safe_codes(self):
        for code in ("mcp_timeout", "mcp_unavailable"):
            registry, client, _ = self.registry()
            client.call.side_effect = MCPAdapterError(code)
            result = registry.execute(TOOL_NAME, {"topic": "overview"})
            self.assertEqual(result.error.code, code)

    def test_unavailable_policy_prevents_discovery(self):
        guard = Guardrails(None, DemoInspector(), MemoryAuditSink())
        client = Mock()
        with self.assertRaises(Exception):
            register_project_tool(ToolRegistry(), client, guard)
        client.discover.assert_not_called()

    def test_connection_configuration_rejects_arbitrary_servers_and_invalid_timeouts(self):
        for value in (0, -1, float("inf"), True):
            with self.assertRaises(ValueError):
                LocalMCPConfig(connect_timeout=value)
        self.assertEqual(LocalMCPConfig().server, "project")


class MCPTransportTests(unittest.TestCase):
    def test_real_sdk_discovers_and_invokes_bundled_stdio_server(self):
        client = LocalMCPClient(LocalMCPConfig())
        tools = client.discover()
        self.assertEqual(tools[0]["name"], "lookup_project_info")
        registry = ToolRegistry(policy=ToolPolicy(allowed_tools=frozenset({TOOL_NAME})))
        guard = Guardrails(
            LocalPolicy(tools=frozenset({TOOL_NAME})), DemoInspector(), MemoryAuditSink()
        )
        register_project_tool(registry, client, guard)
        result = registry.execute(TOOL_NAME, {"topic": "privacy"})
        self.assertTrue(result.success)
        self.assertIn("Source permission", result.data["text"])
        result = registry.execute(TOOL_NAME, {"topic": "not-a-topic"})
        self.assertEqual(result.error.code, "mcp_tool_error")

    def test_connection_and_call_timeouts_and_unavailable_server(self):
        import asyncio
        from unittest.mock import patch

        for failure, expected in (
            ("connect", "mcp_timeout"),
            ("call", "mcp_timeout"),
            ("unavailable", "mcp_unavailable"),
        ):

            class Session:
                async def __aenter__(self):
                    if failure == "connect":
                        await asyncio.sleep(1)
                    if failure == "unavailable":
                        raise OSError("PRIVATE_SERVER_FAILURE")
                    return self

                async def __aexit__(self, *args):
                    pass

                async def list_tools(self):
                    await asyncio.sleep(1)

            with (
                self.subTest(failure=failure),
                patch("mcp.Client", return_value=Session()),
                patch("mcp.stdio_client"),
            ):
                with self.assertRaises(MCPAdapterError) as caught:
                    LocalMCPClient(
                        LocalMCPConfig(connect_timeout=0.01, call_timeout=0.01)
                    ).discover()
                self.assertEqual(caught.exception.code, expected)
                self.assertNotIn("PRIVATE_SERVER_FAILURE", str(caught.exception))

    def test_invalid_config_never_selects_other_processes(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mcp.json"
            for value in (
                '{"command":"arbitrary"}',
                '{"server":"remote"}',
                '{"call_timeout":0}',
                "null",
            ):
                path.write_text(value)
                with self.assertRaises(ValueError):
                    LocalMCPConfig.load(path)

    def test_real_cli_registry_with_fake_model_and_sanitized_trace(self):
        import io
        import json
        import tempfile
        from pathlib import Path
        from contextlib import redirect_stdout, redirect_stderr
        from unittest.mock import patch
        from yoke.app.cli import main
        from yoke.core.contracts import ModelResponse, ToolCall
        from yoke.providers.fake import FakeProvider
        from yoke.storage.event_store import JsonEventStore

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "mcp.json"
            config.write_text('{"server":"project"}')
            policy = root / "policy.json"
            policy.write_text(json.dumps({"tools": [TOOL_NAME]}))
            raw = FakeProvider(
                [
                    ModelResponse(
                        "",
                        "fake",
                        "ollama",
                        tool_calls=(ToolCall(TOOL_NAME, {"topic": "overview"}, "one"),),
                    ),
                    ModelResponse("Static project information retrieved.", "fake", "ollama"),
                ]
            )
            with (
                patch.dict("os.environ", {"MODEL_NAME": "fake"}, clear=True),
                redirect_stdout(io.StringIO()) as output,
                redirect_stderr(io.StringIO()),
            ):
                status = main(
                    [
                        "agent",
                        "Look up project overview",
                        "--mcp-config",
                        str(config),
                        "--policy-file",
                        str(policy),
                        "--trace",
                        "--event-dir",
                        str(root / "events"),
                    ],
                    provider_factory=lambda _: raw,
                )
            self.assertEqual(status, 0)
            self.assertIn("Static project information retrieved.", output.getvalue())
            self.assertIn("static synthetic tutorial data", raw.requests[1].messages[-1].content)
            trace = next((root / "events").glob("*.jsonl")).stem
            events = JsonEventStore(root / "events").read(trace)
            self.assertTrue(
                any(
                    event.tool_name == TOOL_NAME and event.event_type == "tool_completed"
                    for event in events
                )
            )
            self.assertNotIn(
                "static synthetic tutorial data", (root / "events" / (trace + ".jsonl")).read_text()
            )

    def test_python_registration_still_checks_supplied_guard_without_registry_guard(self):
        registry = ToolRegistry()
        guard = Guardrails(LocalPolicy(tools=frozenset()), DemoInspector(), MemoryAuditSink())
        client = Mock()
        client.discover.return_value = [descriptor()]
        register_project_tool(registry, client, guard)
        self.assertFalse(registry.execute(TOOL_NAME, {"topic": "overview"}).success)
        client.call.assert_not_called()
