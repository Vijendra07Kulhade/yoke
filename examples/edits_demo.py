"""Demonstrate rejecting and approving an edit in a disposable workspace."""

import subprocess
import sys
import tempfile
from pathlib import Path

from yoke.storage.event_store import JsonEventStore


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="yoke-edits-") as directory:
        root = Path(directory)
        target = root / "README.md"
        original = "# Project Atlas\nA small demonstration.\n"
        replacement = "# Project Atlas\nA small demonstration with controlled edits.\n"
        target.write_text(original)
        (root / "draft.txt").write_text(replacement)
        events = root / ".yoke" / "events"
        command = [
            sys.executable,
            "-m",
            "yoke",
            "--workspace-root",
            str(root),
            "--event-dir",
            str(events),
            "--allow-writes",
            "--replacement-file",
            "draft.txt",
            "edit",
            "README.md",
        ]
        print(
            "Disposable workspace only; demo supplies fixed rejection and approval inputs.",
            flush=True,
        )
        for answer, expected in (("no", original), ("apply", replacement)):
            print(f"\nCLI input: {answer}", flush=True)
            result = subprocess.run(
                command,
                input=answer + "\n",
                capture_output=True,
                text=True,
                timeout=10,
            )
            print(result.stdout, end="", flush=True)
            print(result.stderr, end="", flush=True)
            if result.returncode != 0 or target.read_text() != expected:
                raise RuntimeError("Edit demonstration did not produce the expected file state.")
            print("README after decision:\n" + target.read_text(), end="", flush=True)
        store = JsonEventStore(events)
        for path in sorted(events.glob("*.jsonl")):
            inspection = store.inspect(path.stem)
            if inspection.incomplete:
                raise RuntimeError("The edit trace was incomplete.")
            print("\nEvents for " + path.stem + ":", flush=True)
            for event in inspection.events:
                print(f"  {event.event_type} proposal={event.proposal_id}", flush=True)
        print(
            "\nNo model or shell was invoked. Temporary workspace is removed on exit.", flush=True
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
