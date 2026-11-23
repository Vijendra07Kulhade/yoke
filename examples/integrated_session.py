"""Lesson 10: compose the existing harness interfaces for an inspectable evaluation.

Defaults to scripted responses. --live explicitly uses configured local Ollama.
Persists only the completed question/final answer, not resumable agent/tool state.
"""

import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path

from yoke.runtime.agent import AgentLoop
from yoke.core.errors import HarnessError
from yoke.app.config import Settings
from yoke.context.builder import ContextBuilder, ContextReport
from yoke.storage.event_store import JsonEventStore
from yoke.observability.events import EventRecorder, ObservedProvider, safe_error_code
from yoke.providers.factory import create_provider
from yoke.context.instructions import load_project_instructions
from yoke.security.policy import ToolPolicy
from yoke.provider import (
    Message,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ToolCall,
)
from yoke.providers.fake import FakeProvider
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.context.skills import SkillRegistry
from yoke.tools.builtin import create_builtin_registry
from yoke.tools.registry import ToolResult
from yoke.tools.workspace import WorkspaceFiles
from yoke.observability.usage import UsageTracker, UsageTrackingProvider

SAMPLE_WORKSPACE = Path(__file__).resolve().parent / "workspace"
TASK = (
    "Inspect the sample repository and explain its structure, major components, "
    "and the path a request follows through the application."
)


def scripted_provider() -> FakeProvider:
    """Scripts tool choices, not tool execution; actual workspace reads still occur."""
    return FakeProvider(
        [
            ModelResponse(
                "",
                "scripted",
                "fake",
                tool_calls=(ToolCall("list_files", {"path": "."}, "list-1"),),
            ),
            ModelResponse(
                "",
                "scripted",
                "fake",
                tool_calls=(
                    ToolCall("read_file", {"path": "README.md"}, "read-1"),
                    ToolCall("read_file", {"path": "hello.py"}, "read-2"),
                ),
            ),
            ModelResponse(
                "Purpose: Project Atlas is a synthetic workspace for read-only tool exercises.\n"
                "Files: README.md describes the example; hello.py defines greet(name).\n"
                "Execution boundary: greet would turn a name into a greeting string. "
                "No HTTP request handler or harness pipeline exists in these sample files. "
                "The harness inspected source as text and did not run it.\n"
                "Evidence: README.md and hello.py. This explanation is scripted, not live inference.",
                "scripted",
                "fake",
            ),
        ]
    )


def evaluate(
    workspace: Path,
    output_dir: Path,
    settings: Settings,
    *,
    provider: ModelProvider | None = None,
    max_iterations: int = 6,
) -> dict[str, object]:
    """Exercise existing APIs; the returned report is explicit application output."""
    files = WorkspaceFiles(ToolPolicy(workspace))
    project = load_project_instructions(files)
    skills = SkillRegistry(files).select(["repository-explainer"])
    builder = ContextBuilder(project_instructions=project, skills=skills)
    registry = create_builtin_registry(workspace_root=workspace)
    sessions = JsonSessionStore(output_dir / "sessions")
    events = JsonEventStore(output_dir / "events")
    session = Session.create(provider=settings.provider, model=settings.model)
    trace = EventRecorder(events, session_id=session.id, entry_point="agent")
    tracker = UsageTracker()
    contexts: list[ContextReport] = []
    completed_tools: list[ToolResult] = []
    result = None
    error_code = None
    try:
        with trace:
            sessions.save(session)
            adapter = create_provider(settings) if provider is None else provider
            observed = ObservedProvider(UsageTrackingProvider(adapter, tracker), trace)
            result = AgentLoop(
                observed,
                registry,
                context_builder=builder,
                on_context=contexts.append,
                on_tool_result=completed_tools.append,
                trace=trace,
                max_iterations=max_iterations,
            ).run(ModelRequest.from_prompt(TASK))
            # This teaching example saves a text summary. Interactive --tools saves full tool turns.
            completed = replace(
                session,
                messages=(Message("user", TASK), Message("assistant", result.response.content)),
            )
            sessions.save(completed)
            session = completed
    except (HarnessError, ValueError, KeyboardInterrupt) as exc:
        error_code = safe_error_code(exc)
    recorded = events.read(trace.trace_id)
    return {
        "status": "completed" if error_code is None else "failed",
        "error_code": error_code,
        "provider": settings.provider,
        "model": settings.model,
        "session_id": session.id,
        "trace_id": trace.trace_id,
        "session_file": str(sessions.directory / f"{session.id}.json"),
        "event_file": str(events.directory / f"{trace.trace_id}.jsonl"),
        "saved_turns": len(session.messages) // 2,
        "model_calls": recorded[-1].model_calls,
        "tools": [
            {
                "tool": event.tool_name,
                "success": event.event_type == "tool_completed",
                "error_code": event.error_code,
            }
            for event in recorded
            if event.event_type in {"tool_completed", "tool_failed"}
        ],
        "inspected_files": [
            tool.data["path"]
            for tool in completed_tools
            if tool.tool == "read_file"
            and tool.success
            and isinstance(tool.data, dict)
            and "path" in tool.data
        ],
        "denied_calls": sum(event.event_type == "policy_denied" for event in recorded),
        "failures": [
            {"stage": event.event_type, "code": event.error_code}
            for event in recorded
            if event.error_code is not None
        ],
        "configured_guidance": {
            "system": True,
            "project": project is not None,
            "selected_skills": [skill.metadata.to_dict() for skill in skills],
        },
        "context_reports": [context.to_dict() for context in contexts],
        "usage": asdict(tracker.totals),
        "answer": result.response.content if result is not None and error_code is None else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Use configured local Ollama instead of scripted responses",
    )
    parser.add_argument("--output-dir", type=Path, default=Path(".yoke/lesson10"))
    args = parser.parse_args(argv)
    try:
        if args.live:
            settings = Settings.from_env()
            if settings.provider != "ollama":
                raise ValueError("This live exercise requires MODEL_PROVIDER=ollama.")
            provider = None
        else:
            settings = Settings("scripted", provider="fake")
            provider = scripted_provider()
        report = evaluate(SAMPLE_WORKSPACE, args.output_dir, settings, provider=provider)
        print(json.dumps(report, indent=2))
        return (
            (130 if report["error_code"] == "cancelled" else 1)
            if report["status"] == "failed"
            else 0
        )
    except (ValueError, HarnessError) as exc:
        print(f"Evaluation error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
