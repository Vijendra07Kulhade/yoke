"""Offline session/task-reference backup, fresh restore, and recovery drill."""

import hashlib
import json
import tempfile
from pathlib import Path

from yoke.core.contracts import Message, ModelResponse
from yoke.core.task_refs import TaskLink
from yoke.context.skills import SkillRegistry
from yoke.observability.events import EventRecorder
from yoke.providers.fake import FakeProvider
from yoke.runtime.conversation import Conversation
from yoke.security.policy import ToolPolicy
from yoke.storage.backup import create_backup, restore_backup, validate_backup
from yoke.storage.event_store import JsonEventStore
from yoke.storage.sessions import JsonSessionStore, Session
from yoke.tools.workspace import WorkspaceFiles


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="yoke-backup-") as directory:
        base = Path(directory)
        project = base / "project"
        project.mkdir()
        credential = "SAMPLE_CREDENTIAL_DO_NOT_COPY_17"
        (project / ".env").write_text("DEMO_CREDENTIAL=" + credential)
        (project / "policy.json").write_text('{"label": "internal"}\n')
        (project / "hello.py").write_text('print("Synthetic recovery fixture")\n')
        skill = project / "skills" / "recovery"
        skill.mkdir(parents=True)
        (skill / "skill.json").write_text(
            json.dumps(
                {
                    "name": "recovery",
                    "description": "Explain synthetic recovery evidence",
                }
            )
        )
        (skill / "SKILL.md").write_text("Use restored evidence and preserve permissions.\n")
        # A synthetic external-system reference only; no real task/database exists.
        link = TaskLink(hashlib.sha256(b"synthetic-task-system").hexdigest(), "DEMO-17")
        session = Session(
            Session.create(provider="ollama", model="scripted").id,
            "ollama",
            "scripted",
            task_links=(link,),
        )
        sessions = JsonSessionStore(project / ".yoke" / "sessions")
        events = JsonEventStore(project / ".yoke" / "events")
        with EventRecorder(events, session_id=session.id, entry_point="library") as trace:
            conversation = Conversation(
                session,
                FakeProvider([ModelResponse("Discussed DEMO-17.", "scripted", "ollama")]),
                sessions,
                trace=trace,
            )
            conversation.send("Discuss the synthetic recovery task.")
        session = sessions.load(session.id)
        archive = base / "backup.zip"
        # All fixture writers are stopped before this explicitly confirmed backup.
        manifest = create_backup(
            project,
            archive,
            includes=(
                ".yoke/sessions",
                ".yoke/events",
                "policy.json",
                "hello.py",
                "skills",
                ".env",
            ),
            quiesced=True,
        )
        if validate_backup(archive) != manifest or credential.encode() in archive.read_bytes():
            raise RuntimeError("Backup validation or credential exclusion failed.")
        destination = base / "recovered"
        restore_backup(archive, destination)
        # Verify every restored byte independently of archive validation.
        for record in manifest["files"]:
            data = (destination / record["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != record["sha256"]:
                raise RuntimeError("Restored content does not match the manifest.")
        recovered_store = JsonSessionStore(destination / ".yoke" / "sessions")
        recovered = recovered_store.load(session.id)
        if recovered.messages != session.messages or recovered.task_links != (link,):
            raise RuntimeError("Restored session/task reference did not survive.")
        if (destination / ".env").exists():
            raise RuntimeError("A sample credential file was restored.")
        restored_trace = JsonEventStore(destination / ".yoke" / "events").inspect(trace.trace_id)
        selected = SkillRegistry(WorkspaceFiles(ToolPolicy(destination))).select(["recovery"])
        if restored_trace.incomplete or len(selected) != 1:
            raise RuntimeError("Restored events or skills are unusable.")
        resumed = Conversation(
            recovered,
            FakeProvider([ModelResponse("Recovery drill resumed.", "scripted", "ollama")]),
            recovered_store,
        )
        resumed.send("Continue the synthetic recovery drill.")
        if recovered_store.load(session.id).messages[-2] != Message(
            "user", "Continue the synthetic recovery drill."
        ):
            raise RuntimeError("Restored conversation could not continue.")
        print(
            json.dumps(
                {
                    "validated_files": len(manifest["files"]),
                    "selected": manifest["includes"],
                    "skipped": manifest["skipped"],
                    "session_id": session.id,
                    "restored_completed_turns": len(recovered.turns),
                    "turns_after_scripted_resume": len(recovered_store.load(session.id).turns),
                    "task_reference": {"store_id": link.store_id, "task_id": link.task_id},
                    "external_task_database_restored": False,
                    "restored_event_count": len(restored_trace.events),
                    "restored_skill": selected[0].metadata.name,
                    "sample_credential_present": False,
                    "consistency": manifest["consistency"],
                    "scope": manifest["scope"],
                },
                indent=2,
            )
        )
        print("Recovery drill passed with a scripted model. Temporary files are removed on exit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
