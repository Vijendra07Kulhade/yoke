"""Offline installed-runtime and persistent-state checks for the Docker exercise."""

import argparse
import errno
import json
import os
import sys
from pathlib import Path

from yoke.app.config import Settings, state_directory
from yoke.core.contracts import ModelRequest, ModelResponse, ToolCall
from yoke.core.errors import HarnessError
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.providers.fake import FakeProvider
from yoke.providers.router import ModelRoute, ModelRouter
from yoke.runtime.conversation import Conversation
from yoke.runtime.runner import TurnRunner
from yoke.security.guardrails import load_guardrails
from yoke.storage.event_store import JsonEventStore
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.tools.builtin import create_builtin_registry

_SESSION_ID = "19" * 16


def check_runtime() -> dict[str, object]:
    """A side-effect-free health check; no model server, state writes or networking."""
    provider = FakeProvider(
        [
            ModelResponse(
                "",
                "scripted",
                "ollama",
                tool_calls=(ToolCall("count_words", {"text": "one two three"}, "count-1"),),
            ),
            ModelResponse("3 words.", "scripted", "ollama"),
        ]
    )
    result = TurnRunner(provider, create_builtin_registry()).run(
        ModelRequest.from_prompt("Count three words.")
    )
    if result.exit_status != 0 or result.tool_results[0].data != {"word_count": 3}:
        raise HarnessError("Offline runtime check failed.")
    return {"status": "ok", "word_count": 3, "model_calls": result.iterations}


def verify_read_only(target: Path) -> None:
    """Probe open permission only; never write/truncate bytes even if writable."""
    try:
        descriptor = os.open(target, os.O_WRONLY | os.O_NOFOLLOW)
    except OSError as error:
        if error.errno == errno.EROFS:
            return
        raise HarnessError(
            "Read-only verification needs EROFS; a permission error alone is not mount proof."
        ) from None
    else:
        os.close(descriptor)
        raise HarnessError("Workspace is writable; mount it read-only for this exercise.")


def run_smoke(workspace: Path, session_dir: Path, event_dir: Path) -> dict[str, object]:
    sessions = JsonSessionStore(session_dir)
    events = JsonEventStore(event_dir)
    if _SESSION_ID in sessions.list_ids():
        session = sessions.load(_SESSION_ID)
        if (session.provider, session.model) != ("ollama", "container-scripted"):
            raise HarnessError("Reserved smoke session belongs to a different configuration.")
    else:
        session = Session(_SESSION_ID, "ollama", "container-scripted")
    guard = load_guardrails()
    registry = create_builtin_registry(workspace_root=workspace, guard=guard)
    fake = FakeProvider(
        [
            ModelResponse(
                "",
                "container-scripted",
                "ollama",
                tool_calls=(ToolCall("read_file", {"path": "README.md"}, "read-1"),),
            ),
            ModelResponse(
                "Read README.md from the selected workspace.", "container-scripted", "ollama"
            ),
        ]
    )
    with EventRecorder(events, session_id=session.id, entry_point="library") as trace:
        router = ModelRouter(
            {"local": ModelRoute("local", Settings("container-scripted"), True)},
            guard,
            factory=lambda _: fake,
            trace=trace,
        )
        conversation = Conversation(
            session,
            ObservedProvider(router, trace),
            sessions,
            registry=registry,
            guard=guard,
            trace=trace,
        )
        result = conversation.send("Read README.md without modifying it.")
        if result.exit_status != 0 or not result.tool_results or not result.tool_results[0].success:
            raise HarnessError("Persistent container smoke check failed.")
    saved = sessions.load(session.id)
    if events.inspect(trace.trace_id).incomplete:
        raise HarnessError("Container smoke trace is incomplete.")
    return {
        "session_id": saved.id,
        "completed_turns": len(saved.turns),
        "trace_id": trace.trace_id,
        "uid": os.getuid(),
        "provider": "scripted local fake",
        "network_calls": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-only", action="store_true", help="Offline health check without state changes"
    )
    parser.add_argument(
        "--verify-read-only",
        action="store_true",
        help="Require a read-only README mount; never write probe bytes",
    )
    parser.add_argument(
        "--workspace-root",
        type=Path,
        default=Path(os.environ.get("YOKE_WORKSPACE_ROOT", "/workspace")),
    )
    args = parser.parse_args(argv)
    try:
        if args.check_only:
            report = check_runtime()
        else:
            if args.verify_read_only:
                verify_read_only(args.workspace_root / "README.md")
            report = run_smoke(
                args.workspace_root,
                Path(state_directory("sessions")),
                Path(state_directory("events")),
            )
            report["read_only_verified"] = args.verify_read_only
        print(json.dumps(report))
        return 0
    except (HarnessError, ValueError) as error:
        print("Error: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
