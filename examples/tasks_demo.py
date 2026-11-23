"""Lesson 14 fake task store workflow; no Beads installation or database required."""

import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from yoke.core.contracts import ModelResponse
from yoke.runtime.conversation import Conversation
from yoke.security.guardrails import DemoInspector, Guardrails, LocalPolicy, MemoryAuditSink
from yoke.providers.fake import FakeProvider
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.tasks.factory import create_task_store
from yoke.tasks import TaskAccessPolicy, TaskService, TaskStatus


def main() -> int:
    audit = MemoryAuditSink()
    guard = Guardrails(LocalPolicy(), DemoInspector(), audit)
    service = TaskService(create_task_store(), guard, TaskAccessPolicy(allow_writes=True))
    # These explicit approvals apply only to synthetic mutations in this demo.
    task = service.create(
        "Review synthetic project notes", notes="Tutorial data only.", approved=True
    )
    session = service.link(
        Session.create(provider="ollama", model="scripted"), task.id, approved=True
    )
    with tempfile.TemporaryDirectory() as directory:
        sessions = JsonSessionStore(Path(directory))
        sessions.save(session)
        initial = service.get(task.id)
        updated = service.update_status(task.id, TaskStatus.IN_PROGRESS, approved=True)
        resumed = Conversation(
            sessions.load(session.id),
            FakeProvider(
                [ModelResponse("Continuing the synthetic discussion.", "scripted", "ollama")]
            ),
            sessions,
        )
        resumed.send("Continue discussing this task.")
        restored = sessions.load(session.id)
        assert restored.task_links == session.task_links
        assert service.get(task.id).status == updated.status
        print(
            json.dumps(
                {
                    "backend": "in-memory fake, not Beads",
                    "created": asdict(initial),
                    "updated_status": updated.status,
                    "session_id": restored.id,
                    "session_task_links": [asdict(link) for link in restored.task_links],
                    "resumed_turns": len(restored.turns),
                    "audit": audit.records,
                },
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
