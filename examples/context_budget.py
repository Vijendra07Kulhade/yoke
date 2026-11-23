"""Offline demonstration: bounded active context, unchanged saved history.

Run from the repository root: python -m examples.context_budget
"""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from yoke.context.builder import ContextBuilder
from yoke.runtime.conversation import Conversation
from yoke.provider import Message, ModelRequest, ModelResponse
from yoke.providers.fake import FakeProvider
from yoke.storage.sessions import JsonSessionStore, Session


def main() -> None:
    prompt = "Say hello briefly."
    budget = ContextBuilder().build(ModelRequest.from_prompt(prompt)).report.used_characters
    with TemporaryDirectory() as directory:
        store = JsonSessionStore(Path(directory))
        session = replace(
            Session.create(provider="fake", model="scripted"),
            messages=(
                Message("user", "Old synthetic context. " * 100),
                Message("assistant", "Old synthetic answer."),
            ),
        )
        store.save(session)
        provider = FakeProvider([ModelResponse("Hello!", "scripted", "fake")])
        reports = []
        conversation = Conversation(
            store.load(session.id),
            provider,
            store,
            context_builder=ContextBuilder(max_characters=budget),
            on_context=reports.append,
        )
        conversation.send(prompt)
        print("Context: " + json.dumps(reports[0].to_dict()))
        print(f"Active history turns: {reports[0].included_history_turns}")
        print(f"Excluded history turns: {reports[0].excluded_history_turns}")
        saved = store.load(session.id)
        print(f"Saved turns after reply: {len(saved.messages) // 2}")
        print(f"Original turn retained: {saved.messages[:2] == session.messages}")
        print("Reply is scripted; no model server or network is used.")


if __name__ == "__main__":
    main()
