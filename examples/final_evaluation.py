"""Final synthetic repository-understanding workflow; external services are fake."""

import argparse
import hashlib
import json
from collections import deque
from pathlib import Path
from uuid import uuid4

from yoke.app.config import Settings
from yoke.context.builder import ContextBuilder
from yoke.core.contracts import ModelResponse, ToolCall
from yoke.integrations.mcp.adapter import TOOL_NAME, register_project_tool
from yoke.knowledge import MarkdownKnowledgeStore
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.providers.fake import FakeProvider
from yoke.providers.gateway import GatewayProvider
from yoke.providers.gateway_config import GatewayConfig
from yoke.providers.router import ModelRoute, ModelRouter
from yoke.providers.transport import HttpResponse
from yoke.runtime.conversation import Conversation
from yoke.security.guardrails import DemoInspector, Guardrails, Label, LocalPolicy, MemoryAuditSink
from yoke.storage.backup import create_backup, restore_backup
from yoke.storage.event_store import JsonEventStore
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.tasks import MemoryTaskStore, TaskAccessPolicy, TaskService
from yoke.tools.builtin import create_builtin_registry

QUESTION = "Understand this repository task: retrieve relevant architecture notes, inspect permitted files and summarize their architecture with note/file sources. Do not modify files."
SUMMARY = "Project Atlas defines greet(name) in hello.py and documents its purpose in README.md. The selected architecture note explains the greeting flow [Architecture.md]. Files were read as text and were not executed or modified. This answer is scripted."


class FakeProjectMCP:
    def __init__(self):
        self.calls = 0

    def discover(self):
        return [
            {
                "name": "lookup_project_info",
                "inputSchema": {
                    "type": "object",
                    "properties": {"topic": {"type": "string"}},
                    "required": ["topic"],
                },
            }
        ]

    def call(self, name, arguments):
        if name != "lookup_project_info" or arguments != {"topic": "architecture"}:
            raise ValueError("Unsupported synthetic MCP query.")
        self.calls += 1
        return {
            "content": [
                {
                    "type": "text",
                    "text": "Synthetic MCP context: the harness validates tool calls through its registry and policy.",
                }
            ],
            "isError": False,
        }


class FakeSummaryGateway:
    def __init__(self, responses):
        self.responses = deque(responses)
        self.attempts = 0
        self.saw_knowledge = False

    def post(self, url, *, body, headers, timeout, max_response_bytes, context=None):
        if context is not None:
            context.check()
        self.attempts += 1
        self.saw_knowledge |= any(
            "Architecture.md" in (message.get("content") or "")
            for message in json.loads(body)["messages"]
        )
        response = self.responses.popleft()
        message = {"role": "assistant", "content": response.content}
        if response.tool_calls:
            message["tool_calls"] = [
                {
                    "id": call.call_id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
                }
                for call in response.tool_calls
            ]
        return HttpResponse(
            200,
            json.dumps(
                {
                    "model": "synthetic-enterprise",
                    "choices": [
                        {
                            "index": 0,
                            "message": message,
                            "finish_reason": "tool_calls" if response.tool_calls else "stop",
                        }
                    ],
                }
            ).encode(),
        )


def _responses():
    return [
        ModelResponse(
            "", "scripted", "ollama", tool_calls=(ToolCall("list_files", {"path": "."}, "list-1"),)
        ),
        ModelResponse(
            "",
            "scripted",
            "ollama",
            tool_calls=(
                ToolCall("read_file", {"path": "README.md"}, "read-1"),
                ToolCall("read_file", {"path": "hello.py"}, "read-2"),
                ToolCall(TOOL_NAME, {"topic": "architecture"}, "mcp-1"),
                ToolCall("read_file", {"path": "../outside.txt"}, "outside-1"),
                ToolCall(
                    "write_file", {"path": "README.md", "content": "Never applied"}, "write-1"
                ),
            ),
        ),
        ModelResponse(SUMMARY, "scripted", "ollama"),
    ]


def _hash_sources(workspace, vault):
    return {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest()
        for root in (workspace, vault)
        for path in root.rglob("*")
        if path.is_file()
    }


def evaluate(root: Path, *, route: str = "local", allow_remote: bool = False) -> dict[str, object]:
    """Create a new synthetic fixture tree, compose real boundaries, then restore state."""
    if route not in {"local", "enterprise"}:
        raise ValueError("Select local or enterprise explicitly.")
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    workspace, vault, state = root / "repository", root / "vault", root / "state"
    workspace.mkdir()
    vault.mkdir()
    state.mkdir(mode=0o700)
    (workspace / "README.md").write_text(
        "# Project Atlas\nhello.py implements greet(name), returning a greeting.\n"
    )
    (workspace / "hello.py").write_text('def greet(name):\n    return f"Hello, {name}!"\n')
    (vault / "Architecture.md").write_text(
        "# Atlas repository architecture\nThe repository's greeting flow starts at greet(name) in hello.py; README.md describes that contract.\n"
    )
    (root / "outside.txt").write_text("SYNTHETIC_OUTSIDE_SENTINEL")
    (state / ".env").write_text("SAMPLE_FINAL_CREDENTIAL_DO_NOT_COPY")
    before = _hash_sources(workspace, vault)
    allowed_tools = frozenset(
        {"count_words", "get_current_time", "read_file", "list_files", TOOL_NAME}
    )
    policy = LocalPolicy(
        tools=allowed_tools,
        remote_labels=frozenset({Label.INTERNAL}) if allow_remote else frozenset(),
    )
    guard = Guardrails(policy, DemoInspector(), MemoryAuditSink())
    task_store = MemoryTaskStore()
    tasks = TaskService(task_store, guard, TaskAccessPolicy(allow_writes=True))
    # Trusted fixture setup only, not model-requested mutation or a real Beads task.
    task = tasks.create("Understand the synthetic Atlas repository", approved=True)
    settings = (
        Settings("synthetic-local")
        if route == "local"
        else Settings("synthetic-enterprise", "https://gateway.example.invalid/v1", "gateway")
    )
    session = tasks.link(
        Session.create(provider=settings.provider, model=settings.model), task.id, approved=True
    )
    tasks.policy = TaskAccessPolicy()
    sessions = JsonSessionStore(state / "sessions")
    sessions.save(session)
    events = JsonEventStore(state / "events")
    mcp = FakeProjectMCP()
    registry = create_builtin_registry(
        workspace_root=workspace, guard=guard, extra_allowed_tools=frozenset({TOOL_NAME})
    )
    register_project_tool(registry, mcp, guard)
    builder = ContextBuilder(knowledge_store=MarkdownKnowledgeStore(vault, guard=guard))
    contexts = []
    constructed = []
    gateway = FakeSummaryGateway(_responses())
    local = FakeProvider(_responses())

    def factory(selected):
        constructed.append(selected.provider)
        if selected.provider == "ollama":
            return local
        return GatewayProvider(
            selected,
            config=GatewayConfig(
                ("https://gateway.example.invalid",), "synthetic-final-token", True
            ),
            transport=gateway,
        )

    with EventRecorder(events, session_id=session.id, entry_point="agent") as trace:
        router = ModelRouter(
            {route: ModelRoute(route, settings, True)},
            guard,
            selection=route,
            factory=factory,
            trace=trace,
        )
        conversation = Conversation(
            session,
            ObservedProvider(router, trace),
            sessions,
            registry=registry,
            guard=guard,
            trace=trace,
            context_builder=builder,
            on_context=contexts.append,
        )
        result = conversation.send(QUESTION)
        if result.error:
            trace.record_failure(result.error)
        denied_mcp = None
        if result.exit_status == 0:
            # A separate narrowed host policy verifies MCP denial without granting
            # any new capability or invoking the fake MCP operation again.
            narrow_guard = Guardrails(LocalPolicy(), DemoInspector(), MemoryAuditSink())
            narrow = create_builtin_registry(
                guard=narrow_guard, extra_allowed_tools=frozenset({TOOL_NAME})
            )
            register_project_tool(narrow, mcp, narrow_guard)
            denied_mcp = narrow.execute(TOOL_NAME, {"topic": "architecture"}, trace=trace)
            if denied_mcp.success:
                raise RuntimeError("MCP policy denial failed.")
    session = sessions.load(session.id)
    recorded = events.inspect(trace.trace_id)
    if recorded.incomplete:
        raise RuntimeError("Final trace was incomplete.")
    serialized_events = json.dumps([event.to_dict() for event in recorded.events])
    if any(
        value in serialized_events
        for value in (
            QUESTION,
            "SYNTHETIC_OUTSIDE_SENTINEL",
            "synthetic-final-token",
            "https://gateway.example.invalid",
        )
    ):
        raise RuntimeError("Trace contained private payload/configuration.")
    unchanged = before == _hash_sources(workspace, vault)
    if not unchanged:
        raise RuntimeError("A repository/vault source was modified.")
    # All fixture state writers are stopped before this explicit local backup.
    archive = root / "harness-state.zip"
    manifest = create_backup(state, archive, includes=("sessions", "events", ".env"), quiesced=True)
    restored = root / "restored-state"
    restore_backup(archive, restored)
    recovered = JsonSessionStore(restored / "sessions").load(session.id)
    for item in manifest["files"]:
        if hashlib.sha256((restored / item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("Restored state checksum mismatch.")
    files = sorted(
        {
            outcome.data["path"]
            for outcome in result.tool_results
            if outcome.tool == "read_file" and outcome.success and isinstance(outcome.data, dict)
        }
    )
    notes = sorted({hit.path for report in contexts for hit in report.knowledge_sources})
    denied = []
    if route == "enterprise" and result.error_code == "guardrail_denied":
        denied.append("remote_processing")
    for outcome in result.tool_results:
        if not outcome.success:
            denied.append("outside_read" if outcome.tool == "read_file" else "unregistered_write")
    if denied_mcp is not None:
        denied.append("mcp_policy_denied")
    return {
        "status": result.status,
        "error_code": result.error_code,
        "route": route,
        "provider": settings.provider,
        "routing_reason": "explicit enterprise selection; current processing policy checked"
        if route == "enterprise"
        else "local default; no fallback",
        "constructed_providers": constructed,
        "fake_gateway_attempts": gateway.attempts,
        "local_calls": len(local.requests),
        "data_left_machine": False,
        "external_services": {
            "task_tracker": "in-memory fake; Beads/Jira not integrated",
            "model": "scripted local or real gateway adapter with fake transport",
            "mcp": "fake client; real registry and policy",
        },
        "task_id": task.id,
        "task_status": tasks.get(task.id).status,
        "task_state_persistence": "task exists only in this process; saved link is not an external store backup",
        "session_id": session.id,
        "saved_turns": len(session.turns),
        "trace_id": trace.trace_id,
        "tools_called": [
            {
                "tool": outcome.tool,
                "success": outcome.success,
                "error_code": outcome.error.code if outcome.error else None,
            }
            for outcome in result.tool_results
        ],
        "notes_accessed": notes,
        "knowledge_sources": [
            {key: value for key, value in hit.to_dict().items() if key != "excerpt"}
            for hit in (contexts[0].knowledge_sources if contexts else ())
        ],
        "knowledge_supplied_to_model": gateway.saw_knowledge
        if route == "enterprise"
        else any(
            "Architecture.md" in message.content
            for request in local.requests
            for message in request.messages
        ),
        "files_accessed": files,
        "denied_operations": denied,
        "mcp_calls": mcp.calls,
        "sources_unchanged": unchanged,
        "summary": result.response.content if result.response else None,
        "backup": {
            "archive": str(archive),
            "validated_files": len(manifest["files"]),
            "restored_session": recovered == session,
            "restored_task_reference": recovered.task_links == session.task_links,
            "external_task_store_restored": False,
            "credential_copied": (restored / ".env").exists(),
        },
        "state_directory": str(state),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", choices=("local", "enterprise"), default="local")
    parser.add_argument(
        "--allow-synthetic-remote",
        action="store_true",
        help="Grant processing only inside this fake-service exercise",
    )
    parser.add_argument("--output-root", type=Path, default=Path("final-evaluations"))
    args = parser.parse_args(argv)
    report = evaluate(
        args.output_root / uuid4().hex, route=args.route, allow_remote=args.allow_synthetic_remote
    )
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
