"""Trusted human preview/approval path, separate from model-directed tool dispatch."""

import argparse
import sys
from pathlib import Path
from uuid import uuid4

from yoke.observability.events import EventRecorder
from yoke.storage.event_store import JsonEventStore
from yoke.tools.edits import EditError, WorkspaceEdits
from yoke.tools.options import workspace_files_from_options
from yoke.security.policy import PolicyDenied
from yoke.security.guardrails import GuardrailDenied


def edit_from_options(args: argparse.Namespace, events: JsonEventStore) -> int:
    files = workspace_files_from_options(args)
    if files is None or not args.replacement_file:
        raise ValueError(
            "edit requires --workspace-root and --replacement-file (workspace-relative)."
        )
    with EventRecorder(events, entry_point="edit") as trace:
        print(f"Trace: {trace.trace_id}\nEvents: {events.directory}", file=sys.stderr)
        editor = WorkspaceEdits(files.policy, trace, allow_writes=args.allow_writes)
        try:
            source = Path(args.replacement_file)
            if source.is_absolute() or ".." in source.parts:
                raise PolicyDenied("Replacement source must be workspace-relative.")
            replacement = files.read_document(args.replacement_file)["content"]
        except (PolicyDenied, GuardrailDenied):
            trace.edit_event("edit_failed", uuid4().hex, error_code="edit_denied")
            raise EditError("Cannot read the workspace replacement source.") from None
        proposal = editor.propose(args.argument, replacement)
        print(f"Proposal: {proposal.id}\n{proposal.diff}", end="", flush=True)
        if not args.allow_writes:
            editor.decide(proposal, approved=False)
            print(
                "Preview only: writes are disabled. Opt in with --allow-writes to review and apply."
            )
            return 1
        try:
            answer = input("Type 'apply' to apply this exact proposal; anything else rejects it: ")
        except EOFError:
            answer = ""
        except KeyboardInterrupt:
            editor.decide(proposal, approved=False)
            raise
        applied = editor.decide(proposal, approved=answer == "apply")
        print("Applied reviewed edit." if applied else "Rejected; target file is unchanged.")
    return 0
