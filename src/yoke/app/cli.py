"""Compose dependencies and dispatch CLI commands."""

import json
import os
import sys
from dataclasses import asdict
from contextlib import nullcontext
from pathlib import Path

from yoke.security.guardrails import load_guardrails
from yoke.app.arguments import build_parser
from yoke.app.edit_cli import edit_from_options
from yoke.app.backup_cli import backup_from_options
from yoke.context.builder import ContextBuilder, ContextReport
from yoke.knowledge import MarkdownKnowledgeStore
from yoke.runtime.conversation import Conversation, validate_replay
from yoke.storage.event_store import JsonEventStore
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.providers.factory import ProviderFactory, create_provider
from yoke.providers.router import ModelRouter
from yoke.providers.routing_config import resolve_routes
from yoke.context.instructions import load_project_instructions
from yoke.core.contracts import ModelProvider, ModelRequest
from yoke.core.errors import HarnessError
from yoke.runtime.runner import RunStatus, TurnRunner
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.context.skills import LoadedSkill, SkillRegistry
from yoke.tools.options import (
    registry_from_options,
    workspace_files_from_options,
)
from yoke.observability.usage import UsageTracker, UsageTrackingProvider

from yoke.app.terminal import (
    print_run_result,
    print_context,
    print_tool_result,
    interactive,
    list_sessions,
    print_usage,
)


def main(argv: list[str] | None = None, *, provider_factory: ProviderFactory | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["memory"]:
        from yoke.app.memory_cli import main as memory_main

        return memory_main(arguments[1:])
    memory = None
    parser = build_parser()
    args = parser.parse_args(argv)
    maintenance = {"backup", "restore", "verify-backup"}
    argument_commands = {"ask", "resume", "agent", "events", "edit"} | maintenance
    if args.command in argument_commands and args.argument is None:
        parser.error(f"{args.command} requires an argument")
    if args.command not in argument_commands and args.argument is not None:
        parser.error(
            "Quote prompts containing spaces; this command does not accept a second argument."
        )
    try:
        if (args.route is not None or args.routing_config is not None) and (
            args.command in maintenance | {"list", "events", "edit"} or args.list_skills
        ):
            raise ValueError("Routing options apply only to model commands.")
        if args.command not in maintenance and (
            args.backup_root is not None
            or args.include
            or args.exclude_secret
            or args.quiesced
            or args.restore_dir is not None
        ):
            raise ValueError(
                "Backup/restore options apply only to backup, restore, and verify-backup."
            )
        if args.command in maintenance:
            if (
                args.tools
                or args.skill
                or args.list_skills
                or args.vault_root is not None
                or args.mcp_config is not None
                or args.project_instructions is not None
                or args.allow_writes
                or args.replacement_file is not None
                or args.trace
            ):
                raise ValueError(
                    "Backup commands use explicit local paths without model, edit or tracing options; pause source writers."
                )
            return backup_from_options(args)
        if args.command != "edit" and (args.allow_writes or args.replacement_file is not None):
            raise ValueError("--allow-writes and --replacement-file apply only to edit.")
        if args.command == "edit" and (
            args.tools
            or args.skill
            or args.list_skills
            or args.vault_root is not None
            or args.mcp_config is not None
            or args.project_instructions is not None
        ):
            raise ValueError("edit uses explicit files and human approval, without model options.")
        if args.vault_root is not None and (
            not args.vault_root.strip() or args.command in {"list", "events"} or args.list_skills
        ):
            raise ValueError("--vault-root requires a nonempty directory and a model command.")
        if args.mcp_config is not None and not (
            args.command == "agent" or (args.command in {"start", "resume"} and args.tools)
        ):
            raise ValueError("--mcp-config requires agent or start/resume with --tools.")
        if args.tools and args.command not in {"start", "resume"}:
            raise ValueError(
                "--tools applies to start and resume; use agent for a one-shot tool run."
            )
        if args.trace or args.command in {"events", "edit"}:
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
        if args.command == "edit":
            return edit_from_options(args, event_store)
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
                return list_sessions(store)
            if args.command == "resume":
                session = store.load(args.argument)
        selected_route, routes = resolve_routes(
            environment,
            selection=args.route,
            config_path=Path(args.routing_config) if args.routing_config is not None else None,
            context_budget=args.context_budget_chars,
            saved=(session.provider, session.model) if args.command == "resume" else None,
            custom_factory=provider_factory is not None,
        )
        settings = selected_route.settings
        if args.command == "start":
            session = Session.create(provider=settings.provider, model=settings.model)
        from yoke.app.memory_cli import extraction_callback, open_project
        from yoke.memory.models import MemoryError
        from yoke.memory.recall import MemoryRecall

        try:
            memory = open_project(Path(args.workspace_root or Path.cwd()), args.guard)
        except (MemoryError, HarnessError, OSError):
            print("Memory unavailable; continuing without recall.", file=sys.stderr)
        context_builder = ContextBuilder(
            max_characters=min(args.context_budget_chars, selected_route.max_context_characters),
            project_instructions=project,
            recall_source=MemoryRecall(memory, args.guard) if memory is not None else None,
            skills=selected,
            knowledge_store=(
                MarkdownKnowledgeStore(
                    Path(args.vault_root), max_file_bytes=args.max_file_bytes, guard=args.guard
                )
                if args.vault_root is not None
                else None
            ),
        )
        memory_warnings: set[str] = set()

        def on_context(report: ContextReport) -> None:
            if report.memory_error is not None and report.memory_error not in memory_warnings:
                print(report.memory_error, file=sys.stderr)
                memory_warnings.add(report.memory_error)
            if args.debug_context:
                print_context(report)

        registry = registry_from_options(args) if args.tools or args.command == "agent" else None
        if args.command in {"start", "resume"}:
            validate_replay(session, registry)
        if provider_factory is None and settings.provider not in {"ollama", "gateway"}:
            raise ValueError("Unsupported MODEL_PROVIDER. Available providers: gateway, ollama")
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
            router = ModelRouter(
                routes, args.guard, selection=selected_route.name, factory=factory, trace=trace
            )
            router.check_route(requires_tools=registry is not None and bool(registry.definitions()))
            provider: ModelProvider = UsageTrackingProvider(router, tracker)
            if trace is not None:
                provider = ObservedProvider(provider, trace)
            if args.command in {"start", "resume"}:
                if args.command == "start":
                    store.save(session)
                print(f"Session: {session.id}\nStorage: {store.directory}")
                interactive(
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
                        on_tool_result=lambda result: print_tool_result(
                            result, show_output=args.show_tool_output
                        ),
                    ),
                    show_tool_output=args.show_tool_output,
                    extract_memory=(
                        extraction_callback(memory, args.guard) if memory is not None else None
                    ),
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
                    on_tool_result=lambda result: print_tool_result(
                        result, show_output=args.show_tool_output
                    ),
                    context_builder=context_builder,
                    on_context=on_context,
                    trace=trace,
                    run_timeout=settings.run_timeout,
                ).run(ModelRequest.from_prompt(prompt))
                print_run_result(result)
                if result.status is RunStatus.COMPLETED and is_agent:
                    print(
                        f"Agent finished after {result.iterations} model call(s).", file=sys.stderr
                    )
                if result.error is not None and trace is not None:
                    trace.record_failure(result.error)
                if args.usage:
                    print_usage(tracker.totals)
                return result.exit_status
            if args.usage:
                print_usage(tracker.totals)
    except (ValueError, HarnessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    finally:
        if memory is not None:
            try:
                memory.close()
            except (HarnessError, OSError):
                print(
                    "Memory cleanup failed; completed command outcome is unchanged.",
                    file=sys.stderr,
                )
        if args.debug_policy and hasattr(args, "guard"):
            for decision in args.guard.audit.records:
                print("Policy: " + json.dumps(decision), file=sys.stderr)
    return 0
