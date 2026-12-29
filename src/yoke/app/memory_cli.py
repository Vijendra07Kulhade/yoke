"""Optional memory commands, separate from the model command parser."""

import argparse
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path
from typing import Callable

from yoke.core.errors import HarnessError
from yoke.memory.config import (
    Settings,
    bind_project,
    database_url,
    load_settings,
    profile_for,
    project_scope,
    save_profile,
    state_from_environment,
)
from yoke.memory.extraction import extraction_input
from yoke.memory.factory import create_memory_backend, require_extra
from yoke.memory.models import MemoryError, MutationResult
from yoke.memory.service import ProjectMemory
from yoke.runtime.limits import RunBudget
from yoke.security.guardrails import Guardrails, load_guardrails
from yoke.storage.sessions import JsonSessionStore, Session


def open_project(workspace: Path, guard: Guardrails) -> ProjectMemory | None:
    state = state_from_environment()
    scope = project_scope(state, workspace)
    if scope is None:
        return None
    profile = profile_for(state, scope.profile_id)
    settings = load_settings(profile)
    guard.check("egress", provider="memory_remote" if settings.remote else "ollama")
    return ProjectMemory(scope, create_memory_backend(profile), state)


def extract_session(
    memory: ProjectMemory, session: Session, guard: Guardrails, *, max_characters: int = 64000
) -> MutationResult:
    source = extraction_input(session, max_characters=max_characters)
    if guard.inspect(asdict(source), "input") != asdict(source):
        raise MemoryError("Session needs sanitization before extraction; nothing was submitted.")
    profile = profile_for(memory.state, memory.scope.profile_id)
    settings = load_settings(profile)
    print(
        json.dumps(
            {
                "session_id": session.id,
                "turns": len(session.turns),
                "latest_exchange": source.latest_exchange.turn_index,
                "previous_context": len(source.previous_context),
                "extraction_destination": settings.llm_url,
                "embedding_destination": settings.embedder_url,
                "database": settings.mode,
                "behavior": "Inferred facts may be added, changed or deleted.",
            }
        ),
        file=sys.stderr,
        flush=True,
    )
    memory.max_extraction_characters = max_characters
    return memory.extract(session, context=RunBudget(settings.timeout))


def extraction_callback(
    memory: ProjectMemory, guard: Guardrails
) -> Callable[[Session], MutationResult]:
    def extract(session: Session) -> MutationResult:
        result = extract_session(memory, session, guard)
        safe = []
        for change in result.changes:
            text = guard.inspect(change.content, "output")
            safe.append(replace(change, content=text if isinstance(text, str) else None))
        return replace(result, changes=tuple(safe))

    return extract


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="yoke memory", description="Optional project memory")
    parser.add_argument(
        "action",
        choices=(
            "init",
            "start",
            "stop",
            "status",
            "doctor",
            "enable",
            "disable",
            "extract",
            "list",
            "search",
            "show",
            "update",
            "forget",
        ),
    )
    parser.add_argument("argument", nargs="?")
    parser.add_argument("text", nargs="?")
    parser.add_argument("--profile", default="default")
    parser.add_argument("--workspace-root", type=Path, default=Path.cwd())
    parser.add_argument("--session")
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--max-extraction-chars", type=int, default=64000)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--policy-file", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--local", action="store_true")
    modes.add_argument("--external", action="store_true")
    parser.add_argument("--port", type=int)
    parser.add_argument("--collection")
    for prefix in ("llm", "embedder"):
        parser.add_argument(f"--{prefix}-provider", choices=("ollama", "openai_compatible"))
        parser.add_argument(f"--{prefix}-model")
        parser.add_argument(f"--{prefix}-url")
    parser.add_argument("--dimensions", type=int)
    parser.add_argument("--timeout", type=float)
    args = parser.parse_intermixed_args(argv)
    memory = None
    try:
        require_extra()
        state = state_from_environment()
        guard = load_guardrails(args.policy_file)
        if args.action == "init":
            if not (args.local or args.external):
                parser.error("init requires --local or --external")
            values = asdict(Settings())
            for key in values:
                value = getattr(args, key, None)
                if value is not None:
                    values[key] = value
            values["mode"] = "external" if args.external else "local"
            settings = Settings(**values)
            previous = state.read("profiles", args.profile)
            if previous is not None and previous.get("settings") != asdict(settings):
                raise MemoryError("Profile has different settings. Use a new --profile.")
            guard.check("egress", provider="memory_remote" if settings.remote else "ollama")
            from yoke.memory.infrastructure import check_database, doctor, initialize_local

            if settings.mode == "local":
                initialize_local(state, args.profile, settings)
            else:
                check_database(database_url(state, args.profile, settings), settings)
            checks = doctor(state, args.profile, settings)
            print(json.dumps(checks))
            if any(value != "ready" for value in checks.values()):
                return 1
            save_profile(state, args.profile, settings)
            return 0
        if args.action in {"start", "stop", "status", "doctor"}:
            from yoke.memory.infrastructure import compose, doctor

            profile = profile_for(state, args.profile)
            settings = load_settings(profile)
            if args.action in {"start", "stop"}:
                print(
                    compose(state, profile.id, settings, "up" if args.action == "start" else "stop")
                )
                return 0
            guard.check("egress", provider="memory_remote" if settings.remote else "ollama")
            if args.action == "status":
                from yoke.memory.infrastructure import check_database

                check_database(database_url(state, profile.id, settings), settings)
                print(json.dumps({"database": "ready", "mode": settings.mode}))
                return 0
            checks = doctor(state, profile.id, settings)
            print(json.dumps(checks))
            return int(any(value != "ready" for value in checks.values()))
        if args.action in {"enable", "disable"}:
            bind_project(state, args.workspace_root, args.profile, enabled=args.action == "enable")
            print("Project memory " + ("enabled." if args.action == "enable" else "disabled."))
            return 0
        memory = open_project(args.workspace_root, guard)
        if memory is None:
            raise MemoryError("Memory is disabled. Run yoke memory enable for this workspace.")
        context = RunBudget(load_settings(profile_for(state, memory.scope.profile_id)).timeout)
        result: object
        if args.action == "extract":
            from yoke.app.config import state_directory

            if args.session is None:
                parser.error("extract requires --session ID")
            session = JsonSessionStore(args.session_dir or Path(state_directory("sessions"))).load(
                args.session
            )
            result = extract_session(
                memory, session, guard, max_characters=args.max_extraction_chars
            )
        elif args.action == "list":
            result = memory.list(limit=args.limit, context=context)
        else:
            if args.argument is None:
                parser.error(args.action + " requires an argument")
            if args.action == "search":
                query = guard.inspect(args.argument, "input")
                if not isinstance(query, str):
                    raise MemoryError("Invalid query inspection result.")
                result = memory.search(query, limit=args.limit, context=context)
            elif args.action == "show":
                result = memory.get(args.argument, context=context)
            elif args.action == "forget":
                result = memory.forget(args.argument, context=context)
            else:
                if args.text is None:
                    parser.error("update requires ID and TEXT")
                text = guard.inspect(args.text, "input")
                if not isinstance(text, str):
                    raise MemoryError("Invalid content inspection result.")
                result = memory.update(args.argument, text, context=context)
        if isinstance(result, tuple):
            output: object = [asdict(item) for item in result]
        else:
            output = asdict(result) if result is not None else None
        print(json.dumps(guard.inspect(output, "output"), ensure_ascii=False))
        return int(isinstance(result, MutationResult) and result.status != "confirmed")
    except (HarnessError, ValueError, OSError) as exc:
        # Only validated harness errors are safe to render. Never render transport errors.
        print(
            "Error: "
            + (
                str(exc)
                if isinstance(exc, HarnessError)
                else "Memory configuration or state unavailable."
            ),
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        print(
            "Cancelled; inspect pending memory operation receipts before retrying.", file=sys.stderr
        )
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
