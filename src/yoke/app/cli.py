"""One-shot prompts and interactive, locally saved conversations."""

import argparse
import json
import os
import sys
from dataclasses import asdict
from contextlib import nullcontext
from pathlib import Path

from yoke.security.guardrails import GuardedProvider, load_guardrails
from yoke.app.config import Settings, state_directory
from yoke.context.builder import ContextBuilder, ContextReport
from yoke.runtime.conversation import Conversation, validate_replay
from yoke.storage.event_store import EventStoreError, JsonEventStore
from yoke.observability.events import EventRecorder, ObservedProvider, safe_tool_error_code
from yoke.providers.factory import ProviderFactory, create_provider
from yoke.context.instructions import load_project_instructions
from yoke.core.contracts import ModelProvider, ModelRequest
from yoke.core.errors import HarnessError
from yoke.runtime.runner import RunResult, RunStatus, TurnRunner
from yoke.storage.sessions import JsonSessionStore, Session, SessionError, SessionStore
from yoke.context.skills import LoadedSkill, SkillRegistry
from yoke.tools.options import (
    add_workspace_options,
    registry_from_options,
    workspace_files_from_options,
)
from yoke.tools.registry import ToolResult
from yoke.observability.usage import UsageTotals, UsageTracker, UsageTrackingProvider


def main(argv: list[str] | None = None, *, provider_factory: ProviderFactory | None = None) -> int:
    parser = argparse.ArgumentParser(prog="yoke", description="Yoke: a local AI agent harness.")
    parser.add_argument(
        "command",
        nargs="?",
        default="start",
        help="start, list, resume ID, events ID, ask PROMPT, agent PROMPT, or a quoted one-shot prompt",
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
    args = parser.parse_args(argv)
    if args.command in {"ask", "resume", "agent", "events"} and args.argument is None:
        parser.error(f"{args.command} requires an argument")
    if args.command not in {"ask", "resume", "agent", "events"} and args.argument is not None:
        parser.error(
            "Quote prompts containing spaces; only ask, agent, resume, and events take a second argument"
        )
    try:
        if args.mcp_config is not None and not (
            args.command == "agent" or (args.command in {"start", "resume"} and args.tools)
        ):
            raise ValueError("--mcp-config requires agent or start/resume with --tools.")
        if args.tools and args.command not in {"start", "resume"}:
            raise ValueError(
                "--tools applies to start and resume; use agent for a one-shot tool run."
            )
        if args.trace or args.command == "events":
            if not args.event_dir.strip():
                raise ValueError("Event directory must not be empty.")
            event_store = JsonEventStore(Path(args.event_dir))
        if args.command == "events":
            inspection = event_store.inspect(args.argument)
            for event in inspection.events:
                print(json.dumps(event.to_dict()))
            for diagnostic in inspection.diagnostics:
                print(
                    f"Warning: incomplete inspection: {diagnostic.trace_id} {diagnostic.code}",
                    file=sys.stderr,
                )
            return 4 if inspection.incomplete else 0
        args.guard = load_guardrails(Path(args.policy_file) if args.policy_file else None)
        environment = dict(os.environ)
        if args.request_timeout is not None:
            environment["MODEL_REQUEST_TIMEOUT"] = str(args.request_timeout)
        if args.max_response_bytes is not None:
            environment["MODEL_MAX_RESPONSE_BYTES"] = str(args.max_response_bytes)
        if args.run_timeout is not None:
            environment["YOKE_RUN_TIMEOUT"] = str(args.run_timeout)
        if args.command == "list" and args.skill:
            raise ValueError("Skill selection applies to model commands, not session listing.")
        files = (
            workspace_files_from_options(args)
            if args.command != "list" or args.list_skills
            else None
        )
        if (args.skill or args.list_skills) and files is None:
            raise ValueError("Skill discovery and selection require --workspace-root.")
        if args.list_skills:
            if files is None:
                raise ValueError("Skill discovery requires --workspace-root.")
            if args.command != "start" or args.skill:
                raise ValueError("Use --list-skills alone, without a command or --skill selection.")
            print(json.dumps([item.to_dict() for item in SkillRegistry(files).discover()]))
            return 0
        selected: tuple[LoadedSkill, ...] = ()
        if args.skill:
            if files is None:
                raise ValueError("Skill selection requires --workspace-root.")
            selected = SkillRegistry(files).select(args.skill)
        project = load_project_instructions(files) if files is not None else None
        if args.project_instructions is not None:
            if not args.project_instructions.strip():
                raise ValueError("Project instructions must be nonempty text when supplied.")
            project = (
                project + "\n\nExplicit CLI guidance:\n" + args.project_instructions
                if project
                else args.project_instructions
            )
        factory = create_provider if provider_factory is None else provider_factory
        if args.command in {"start", "list", "resume"}:
            if not args.session_dir.strip():
                raise ValueError("Session directory must not be empty.")
            store = JsonSessionStore(Path(args.session_dir))
            if args.command == "list":
                return _list_sessions(store)
            if args.command == "resume":
                session = store.load(args.argument)
                # Resume the saved model selection using the current endpoint configuration.
                settings = Settings.from_env(
                    {
                        **environment,
                        "MODEL_PROVIDER": session.provider,
                        "MODEL_NAME": session.model,
                    }
                )
            else:
                settings = Settings.from_env(environment)
                session = Session.create(provider=settings.provider, model=settings.model)
        else:
            settings = Settings.from_env(environment)
        context_builder = ContextBuilder(
            max_characters=args.context_budget_chars,
            project_instructions=project,
            skills=selected,
        )
        on_context = _print_context if args.debug_context else None
        registry = registry_from_options(args) if args.tools or args.command == "agent" else None
        if args.command in {"start", "resume"}:
            validate_replay(session, registry)
        if provider_factory is None and settings.provider not in {"ollama", "gateway"}:
            raise ValueError("Unsupported MODEL_PROVIDER. Available providers: gateway, ollama")
        args.guard.check("egress", provider=settings.provider)
        if args.command == "resume":
            if args.guard.inspect(asdict(session), "output") != asdict(session):
                raise ValueError("Saved session requires offline sanitization before resume.")
        tracker = UsageTracker()
        tracing = (
            EventRecorder(
                event_store,
                session_id=session.id if args.command in {"start", "resume"} else None,
                entry_point=args.command
                if args.command in {"start", "resume", "agent", "ask"}
                else "ask",
            )
            if args.trace
            else nullcontext()
        )
        with tracing as trace:
            if trace is not None:
                print(f"Trace: {trace.trace_id}\nEvents: {event_store.directory}", file=sys.stderr)
            provider: ModelProvider = UsageTrackingProvider(
                GuardedProvider(factory(settings), args.guard, settings.provider), tracker
            )
            if trace is not None:
                provider = ObservedProvider(provider, trace)
            if args.command in {"start", "resume"}:
                if args.command == "start":
                    store.save(session)
                print(f"Session: {session.id}\nStorage: {store.directory}")
                _interactive(
                    Conversation(
                        session,
                        provider,
                        store,
                        guard=args.guard,
                        context_builder=context_builder,
                        on_context=on_context,
                        trace=trace,
                        run_timeout=settings.run_timeout,
                        registry=registry,
                        max_iterations=args.max_iterations,
                        max_tool_calls=args.max_tool_calls,
                        on_tool_result=lambda result: _print_tool_result(
                            result, show_output=args.show_tool_output
                        ),
                    ),
                    show_tool_output=args.show_tool_output,
                )
            else:
                is_agent = args.command == "agent"
                prompt = args.argument if args.command in {"ask", "agent"} else args.command
                result = TurnRunner(
                    provider,
                    registry,
                    guard=args.guard,
                    max_iterations=args.max_iterations,
                    max_tool_calls=args.max_tool_calls,
                    on_tool_result=lambda result: _print_tool_result(
                        result, show_output=args.show_tool_output
                    ),
                    context_builder=context_builder,
                    on_context=on_context,
                    trace=trace,
                    run_timeout=settings.run_timeout,
                ).run(ModelRequest.from_prompt(prompt))
                _print_run_result(result)
                if result.status is RunStatus.COMPLETED and is_agent:
                    print(
                        f"Agent finished after {result.iterations} model call(s).", file=sys.stderr
                    )
                if result.error is not None and trace is not None:
                    trace.record_failure(result.error)
                if args.usage:
                    _print_usage(tracker.totals)
                return result.exit_status
            if args.usage:
                _print_usage(tracker.totals)
    except (ValueError, HarnessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    finally:
        if args.debug_policy and hasattr(args, "guard"):
            for decision in args.guard.audit.records:
                print("Policy: " + json.dumps(decision), file=sys.stderr)
    return 0


def _print_run_result(result: RunResult, *, interactive: bool = False) -> None:
    if result.response is not None and result.status in {RunStatus.COMPLETED, RunStatus.TRUNCATED}:
        prefix = "assistant> " if interactive else ""
        print(prefix + result.response.content)
    if result.error is not None:
        print(f"Error: {result.error}", file=sys.stderr)


def _print_context(report: ContextReport) -> None:
    print("Context: " + json.dumps(report.to_dict()), file=sys.stderr)


def _print_tool_result(result: ToolResult, *, show_output: bool = False) -> None:
    payload = (
        result.to_dict()
        if show_output
        else {
            "tool": "unregistered"
            if result.error and result.error.code == "unknown_tool"
            else result.tool,
            "success": result.success,
            "error_code": safe_tool_error_code(result.error.code) if result.error else None,
        }
    )
    print("Tool result: " + json.dumps(payload, allow_nan=False), file=sys.stderr)


def _interactive(conversation: Conversation, *, show_tool_output: bool = False) -> None:
    print("Type /history to inspect messages, /exit to leave. Completed turns are saved.")
    _print_history(conversation.session, show_tool_output=show_tool_output)
    while True:
        try:
            text = input("you> ")
        except EOFError:
            print()
            break
        if text.strip() == "/exit":
            break
        if text.strip() == "/history":
            _print_history(conversation.session, show_tool_output=show_tool_output)
            continue
        if not text.strip():
            continue
        try:
            result = conversation.send(text)
            if isinstance(result.error, EventStoreError):
                raise result.error
        except (SessionError, EventStoreError):
            raise
        except HarnessError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            continue
        _print_run_result(result, interactive=True)
        if result.status is RunStatus.CANCELLED:
            raise KeyboardInterrupt
    print(f"Session saved: {conversation.session.id}")


def _print_history(session: Session, *, show_tool_output: bool = False) -> None:
    turns = len(session.turns)
    label = "turn" if turns == 1 else "turns"
    print(f"History for session {session.id} ({turns} completed {label}):", flush=True)
    if session.task_links:
        print("Linked tasks: " + ", ".join(link.task_id for link in session.task_links))
    if not session.messages:
        print("No completed turns in this session. Only successful user/assistant turns are saved.")
    else:
        for message in session.messages:
            if message.role == "tool" and not show_tool_output:
                feedback = json.loads(message.content)
                print(f"tool> {message.tool_name}: success={feedback['success']}")
            elif message.tool_calls and not show_tool_output:
                print(f"assistant> Requested {len(message.tool_calls)} tool call(s).")
            else:
                print(f"{message.role}> {message.content}")
    print("End of history.", flush=True)


def _list_sessions(store: SessionStore) -> int:
    ids = store.list_ids()
    if not ids:
        print("No saved sessions.")
    status = 0
    for session_id in ids:
        try:
            session = store.load(session_id)
        except SessionError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            status = 1
            continue
        print(f"{session.id}  {session.provider}/{session.model}  turns={len(session.turns)}")
    return status


def _print_usage(totals: UsageTotals) -> None:
    print(
        f"Token usage (reported): input={totals.input_tokens} output={totals.output_tokens}; "
        f"responses={totals.responses} missing_input={totals.missing_input_responses} "
        f"missing_output={totals.missing_output_responses}; "
        f"cached_input={totals.cached_input_tokens} cache_hits={totals.cache_hits} "
        f"missing_cached_input={totals.missing_cached_input_responses}",
        file=sys.stderr,
    )
