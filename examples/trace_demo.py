"""Create successful and failed local traces using scripted responses, without inference."""

import argparse
from pathlib import Path

from yoke.runtime.agent import AgentLoop, IterationLimitError
from yoke.storage.event_store import JsonEventStore
from yoke.observability.events import EventRecorder, ObservedProvider
from yoke.provider import ModelRequest, ModelResponse, ModelUnavailableError, ToolCall
from yoke.providers.fake import FakeProvider
from yoke.tools.builtin import create_builtin_registry


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-dir", type=Path, default=Path(".yoke/events"))
    args = parser.parse_args()
    store = JsonEventStore(args.event_dir)
    count = ModelResponse(
        "", "scripted", "fake", tool_calls=(ToolCall("count_words", {"text": "hello local tools"}),)
    )
    denied = ModelResponse(
        "", "scripted", "fake", tool_calls=(ToolCall("read_file", {"path": "../outside.txt"}),)
    )
    final = ModelResponse("Scripted final answer", "scripted", "fake")
    workspace = Path(__file__).resolve().parent / "workspace"
    scenarios = (
        ("success", [count, final], 6),
        ("provider_failure", [ModelUnavailableError("Synthetic unavailable model")], 6),
        ("policy_denial_handled", [denied, final], 6),
        ("iteration_limit", [count], 1),
    )
    for name, replies, limit in scenarios:
        trace = EventRecorder(store, entry_point="agent")
        provider = FakeProvider(replies)
        try:
            with trace:
                AgentLoop(
                    ObservedProvider(provider, trace),
                    create_builtin_registry(workspace_root=workspace),
                    trace=trace,
                    max_iterations=limit,
                ).run(ModelRequest.from_prompt("Synthetic trace exercise"))
        except (ModelUnavailableError, IterationLimitError):
            pass  # Expected failure scenarios have already emitted terminal events.
        print(f"\n{name}: {trace.trace_id}")
        for event in store.read(trace.trace_id):
            code = f" error={event.error_code}" if event.error_code else ""
            print(f"{event.sequence:02d} {event.event_type} {event.duration_ms:.2f}ms{code}")
    print(f"\nSaved metadata-only traces in {store.directory}")
    print("Inspect with: python -m yoke events TRACE_ID")
    print("Responses were scripted; no model inference or network was used.")


if __name__ == "__main__":
    main()
