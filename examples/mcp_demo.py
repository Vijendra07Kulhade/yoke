"""Lesson 13: real bundled stdio MCP server and scripted model; no network."""

import argparse
import json
from pathlib import Path

from yoke.core.contracts import ModelRequest, ModelResponse, ToolCall
from yoke.storage.event_store import JsonEventStore
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.security.guardrails import (
    DemoInspector,
    GuardedProvider,
    Guardrails,
    LocalPolicy,
    MemoryAuditSink,
)
from yoke.integrations.mcp.adapter import (
    TOOL_NAME,
    LocalMCPClient,
    LocalMCPConfig,
    register_project_tool,
)
from yoke.providers.fake import FakeProvider
from yoke.runtime.runner import TurnRunner
from yoke.tools.builtin import create_builtin_registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deny", action="store_true", help="Demonstrate invocation denial after discovery"
    )
    parser.add_argument("--event-dir", type=Path, default=Path(".yoke/lesson13-demo/events"))
    args = parser.parse_args(argv)
    audit = MemoryAuditSink()
    guard = Guardrails(
        LocalPolicy(tools=frozenset() if args.deny else frozenset({TOOL_NAME})),
        DemoInspector(),
        audit,
    )
    registry = create_builtin_registry(guard=guard, extra_allowed_tools=frozenset({TOOL_NAME}))
    register_project_tool(registry, LocalMCPClient(LocalMCPConfig()), guard)
    model = FakeProvider(
        [
            ModelResponse(
                "",
                "scripted-model",
                "ollama",
                tool_calls=(ToolCall(TOOL_NAME, {"topic": "overview"}, "demo-one"),),
            ),
            ModelResponse(
                "Invocation denied by local policy."
                if args.deny
                else "The MCP server supplied static tutorial project information.",
                "scripted-model",
                "ollama",
            ),
        ]
    )
    with EventRecorder(JsonEventStore(args.event_dir), entry_point="agent") as trace:
        result = TurnRunner(
            ObservedProvider(GuardedProvider(model, guard, "ollama"), trace),
            registry,
            guard=guard,
            trace=trace,
        ).run(ModelRequest.from_prompt("Look up the project overview."))
        if result.error is not None:
            trace.record_failure(result.error)
    tool = result.tool_results[0] if result.tool_results else None
    print(
        json.dumps(
            {
                "status": result.status,
                "answer": result.response.content if result.response else None,
                "model_calls": result.iterations,
                "tool_success": tool.success if tool else None,
                "tool_error": tool.error.code if tool and tool.error else None,
                "trace_id": trace.trace_id,
                "audit": audit.records,
            },
            indent=2,
        )
    )
    return result.exit_status


if __name__ == "__main__":
    raise SystemExit(main())
