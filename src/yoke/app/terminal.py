"""Terminal rendering and the interactive conversation lifecycle.

Runtime configuration and provider construction belong to the CLI composition module.
"""

from collections.abc import Callable
from dataclasses import asdict
from yoke.memory.models import MutationResult
import json
import sys

from yoke.context.builder import ContextReport
from yoke.core.contracts import ToolResult
from yoke.core.errors import HarnessError
from yoke.observability.events import safe_tool_error_code
from yoke.observability.usage import UsageTotals
from yoke.runtime.conversation import Conversation
from yoke.runtime.runner import RunResult, RunStatus
from yoke.storage.event_store import EventStoreError
from yoke.storage.sessions import Session, SessionError, SessionStore


def print_run_result(result: RunResult, *, interactive: bool = False) -> None:
    if result.response is not None and result.status in {RunStatus.COMPLETED, RunStatus.TRUNCATED}:
        prefix = "assistant> " if interactive else ""
        print(prefix + result.response.content)
    if result.error is not None:
        print(f"Error: {result.error}", file=sys.stderr)


def print_context(report: ContextReport) -> None:
    print("Context: " + json.dumps(report.to_dict()), file=sys.stderr)


def print_tool_result(result: ToolResult, *, show_output: bool = False) -> None:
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


def interactive(
    conversation: Conversation,
    *,
    show_tool_output: bool = False,
    extract_memory: Callable[[Session], MutationResult] | None = None,
) -> None:
    print(
        "Type /history to inspect messages, /memory extract to save memories, /exit to leave. Completed turns are saved."
    )
    print_history(conversation.session, show_tool_output=show_tool_output)
    while True:
        try:
            text = input("you> ")
        except EOFError:
            print()
            break
        if text.strip() == "/memory extract":
            if extract_memory is None:
                print(
                    "Memory extraction unavailable. Install and enable project memory.",
                    file=sys.stderr,
                )
            else:
                try:
                    outcome = extract_memory(conversation.session)
                    print(json.dumps(asdict(outcome), ensure_ascii=False))
                except (HarnessError, OSError) as exc:
                    detail = (
                        str(exc) if isinstance(exc, HarnessError) else "Memory state unavailable."
                    )
                    print(
                        f"Memory extraction did not finish cleanly: {detail} "
                        "Inspect operation receipts before retrying.",
                        file=sys.stderr,
                    )
            continue
        if text.strip() == "/exit":
            break
        if text.strip() == "/history":
            print_history(conversation.session, show_tool_output=show_tool_output)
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
        print_run_result(result, interactive=True)
        if result.status is RunStatus.CANCELLED:
            raise KeyboardInterrupt
    print(f"Session saved: {conversation.session.id}")


def print_history(session: Session, *, show_tool_output: bool = False) -> None:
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


def list_sessions(store: SessionStore) -> int:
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


def print_usage(totals: UsageTotals) -> None:
    print(
        f"Token usage (reported): input={totals.input_tokens} output={totals.output_tokens}; "
        f"responses={totals.responses} missing_input={totals.missing_input_responses} "
        f"missing_output={totals.missing_output_responses}; "
        f"cached_input={totals.cached_input_tokens} cache_hits={totals.cache_hits} "
        f"missing_cached_input={totals.missing_cached_input_responses}",
        file=sys.stderr,
    )
