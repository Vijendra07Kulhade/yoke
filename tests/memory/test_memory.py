import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from yoke.context.builder import ContextBuilder
from yoke.context.feedback import FeedbackBudget
from yoke.core.contracts import (
    Message,
    ModelRequest,
    ModelResponse,
    ToolCall,
    ToolResult,
    ToolError,
)
from yoke.core.transcript import CompletedTurn
from yoke.memory.adapters.mem_base import MemBaseAdapter
from yoke.memory.config import (
    Settings,
    bind_project,
    load_settings,
    profile_for,
    project_scope,
    save_profile,
)
from yoke.memory.extraction import encode_input, extraction_input
from yoke.memory.factory import create_memory_backend
from yoke.memory.models import (
    MemoryError,
    MemoryHit,
    MutationResult,
    MemoryProfile,
    MemoryRecord,
    MemoryScope,
    MemoryScopeError,
    MemoryUnavailable,
)
from yoke.memory.service import ProjectMemory
from yoke.memory.state import MemoryState
from yoke.providers.fake import FakeProvider
from yoke.runtime.limits import RunBudget
from yoke.runtime.runner import RunStatus, TurnRunner
from yoke.storage.sessions import Session
from yoke.tools.builtin import create_builtin_registry


def session(*pairs):
    return Session(
        id="a" * 32,
        provider="ollama",
        model="fake",
        turns=tuple(
            CompletedTurn((Message("user", user), Message("assistant", answer)))
            for user, answer in pairs
        ),
    )


class SDKFailure(Exception):
    pass


class FakeSDK:
    """SDK-shaped double exercising adapter scope and translation, without inference."""

    def __init__(self):
        self.records = {}
        self.calls = []
        self.closed = False

    def add(self, messages, *, scope, metadata):
        self.calls.append((messages, metadata))
        record = SimpleNamespace(
            id=str(len(self.records) + 1),
            content="stored fact",
            memory_type="semantic",
            scope=scope,
            metadata=metadata,
        )
        self.records[record.id] = record
        return SimpleNamespace(
            scope=scope,
            results=[SimpleNamespace(id=record.id, event="ADD", content=record.content)],
        )

    def get(self, record_id):
        return self.records.get(record_id)

    def list(self, *, scope, limit):
        return [r for r in self.records.values() if r.scope == scope][:limit]

    def search(self, query, *, scope, limit, combine_scopes):
        assert not combine_scopes
        return [SimpleNamespace(record=r, score=1.0) for r in self.list(scope=scope, limit=limit)]

    def update(self, record_id, *, content, metadata):
        self.records[record_id].content = content
        self.records[record_id].metadata.update(metadata)
        return self.records[record_id]

    def delete(self, record_id):
        del self.records[record_id]

    def close(self):
        self.closed = True


def adapter():
    sdk = FakeSDK()
    backend = MemBaseAdapter(
        sdk, scope_factory=lambda **kw: SimpleNamespace(**kw), errors=(SDKFailure,)
    )
    return sdk, backend


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = MemoryState(Path(self.temp.name) / "state")
        self.scope = MemoryScope("default", "project-a")
        self.sdk, self.backend = adapter()
        self.memory = ProjectMemory(self.scope, self.backend, self.state)
        self.context = RunBudget(30)

    def test_empty_single_and_all_turns_split_exactly(self):
        with self.assertRaises(MemoryError):
            extraction_input(session())
        single = extraction_input(session(("a", "b")))
        self.assertEqual(single.previous_context, ())
        source = extraction_input(session(("a", "b"), ("c", "d"), ("e", "f")))
        self.assertEqual(source.latest_exchange.turn_index, 3)
        self.assertEqual([turn.turn_index for turn in source.previous_context], [1, 2])
        self.assertEqual(source.latest_exchange.user, "e")
        self.assertEqual(json.loads(encode_input(source))["previous_context"][0]["assistant"], "b")

    def test_tool_payload_and_reasoning_never_selected(self):
        # Valid saved tool turns retain tool output, while extraction selects endpoints only.
        turn = CompletedTurn(
            (
                Message("user", "question"),
                Message("assistant", "intermediate", tool_calls=(ToolCall("unknown", {}, "id"),)),
                Message(
                    "tool",
                    json.dumps(
                        ToolResult(
                            "unknown", False, error=ToolError("unknown_tool", "private file")
                        ).to_dict()
                    ),
                    tool_name="unknown",
                    tool_call_id="id",
                ),
                Message("assistant", "final"),
            ),
            tool_results=(
                ToolResult("unknown", False, error=ToolError("unknown_tool", "unknown")),
            ),
        )
        saved = Session(id="b" * 32, provider="ollama", model="fake", turns=(turn,))
        text = encode_input(extraction_input(saved))
        self.assertNotIn("private file", text)
        self.assertNotIn("intermediate", text)
        self.assertIn("final", text)

    def test_oversize_fails_before_any_submission(self):
        self.memory.max_extraction_characters = 10
        with self.assertRaises(MemoryError):
            self.memory.extract(session(("a", "b")), context=self.context)
        self.assertEqual(self.sdk.calls, [])
        self.assertFalse(self.state.root.exists())

    def test_extraction_payload_and_durable_content_free_receipt(self):
        result = self.memory.extract(
            session(("earlier", "answer"), ("latest", "final")), context=self.context
        )
        self.assertEqual(result.status, "confirmed")
        body, metadata = self.sdk.calls[0]
        self.assertIn("previous_context", body[0]["content"])
        self.assertIn("latest_exchange", body[2]["content"])
        self.assertEqual(metadata["through_turn"], 2)
        receipt = self.state.read("operations", result.operation_id)
        self.assertEqual(receipt["state"], "confirmed")
        self.assertNotIn("earlier", json.dumps(receipt))
        self.assertEqual(receipt["record_ids"], ["1"])

    def test_provider_scope_search_update_delete_and_close(self):
        self.memory.extract(session(("a", "b")), context=self.context)
        self.assertEqual(len(self.memory.list(limit=5, context=self.context)), 1)
        self.assertEqual(
            self.memory.search("fact", limit=5, context=self.context)[0].record.id, "1"
        )
        other = ProjectMemory(MemoryScope("default", "project-b"), self.backend, self.state)
        self.assertEqual(other.search("fact", limit=5, context=self.context), ())
        with self.assertRaises(MemoryScopeError):
            other.forget("1", context=self.context)
        self.assertIsNotNone(self.sdk.get("1"))
        self.memory.update("1", "corrected", context=self.context)
        self.assertEqual(self.memory.get("1", context=self.context).content, "corrected")
        self.memory.forget("1", context=self.context)
        self.assertEqual(self.memory.list(limit=5, context=self.context), ())
        self.memory.close()
        self.assertTrue(self.sdk.closed)

    def test_ambiguous_write_records_unknown_and_never_retries(self):
        with patch.object(self.sdk, "add", side_effect=SDKFailure("secret endpoint")) as add:
            result = self.memory.extract(session(("a", "b")), context=self.context)
        self.assertEqual(result.status, "unknown")
        self.assertEqual(add.call_count, 1)
        receipt = self.state.read("operations", result.operation_id)
        self.assertEqual(receipt["state"], "unknown")
        self.assertNotIn("secret", json.dumps(asdict(result)))

    def test_receipt_failure_after_remote_success_reports_uncertainty(self):
        original = self.state.write
        calls = 0

        def write(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("disk full")
            original(*args)

        with patch.object(self.state, "write", side_effect=write):
            with self.assertRaisesRegex(MemoryError, "uncertain"):
                self.memory.extract(session(("a", "b")), context=self.context)
        self.assertEqual(len(self.sdk.calls), 1)
        self.assertEqual(len(self.sdk.records), 1)

    def test_factory_allows_replacement_without_importing_sdk(self):
        profile = MemoryProfile("p", "replacement", "unused")
        with patch("importlib.import_module", side_effect=AssertionError("SDK import")):
            result = create_memory_backend(
                profile, adapters={"replacement": lambda _: self.backend}
            )
        self.assertIs(result, self.backend)
        with self.assertRaises(MemoryUnavailable):
            create_memory_backend(profile, adapters={})

    def test_private_state_symlinks_versions_and_writer_lock(self):
        self.state.write("operations", "sample", {"state": "submitted"})
        path = self.state.path("operations", "sample")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_text('{"version": true}')
        with self.assertRaises(MemoryError):
            self.state.read("operations", "sample")
        path.write_text('{"version": 99}')
        with self.assertRaises(MemoryError):
            self.state.read("operations", "sample")
        path.unlink()
        path.symlink_to(Path(self.temp.name) / "outside")
        with self.assertRaises(MemoryError):
            self.state.write("operations", "sample", {})
        with self.state.writer("default"):
            with self.assertRaises(MemoryError):
                with self.state.writer("default"):
                    pass

    def test_project_binding_stable_and_profile_immutable(self):
        save_profile(self.state, "default", Settings())
        workspace = Path(self.temp.name)
        self.assertIsNone(project_scope(self.state, workspace))
        bind_project(self.state, workspace, "default", enabled=True)
        scope = project_scope(self.state, workspace)
        bind_project(self.state, workspace, "default", enabled=False)
        self.assertIsNone(project_scope(self.state, workspace))
        bind_project(self.state, workspace, "default", enabled=True)
        self.assertEqual(project_scope(self.state, workspace), scope)
        self.assertEqual(load_settings(profile_for(self.state, "default")), Settings())
        with self.assertRaises(MemoryError):
            save_profile(self.state, "default", Settings(dimensions=5))

    def test_mismatched_operation_id_never_confirms_receipt(self):
        with patch.object(
            self.backend, "extract", return_value=MutationResult("wrong", "confirmed", ())
        ):
            with self.assertRaisesRegex(MemoryError, "operation ID"):
                self.memory.extract(session(("a", "b")), context=self.context)
        receipt_path = next((self.state.root / "operations").glob("*.json"))
        receipt = self.state.read("operations", receipt_path.stem)
        self.assertEqual(receipt["state"], "unknown")
        self.assertEqual(receipt["record_ids"], [])

    def test_expired_context_prevents_list_and_get_dispatch(self):
        context = Mock(check=Mock(side_effect=MemoryError("expired")))
        with (
            patch.object(self.backend, "list") as listing,
            patch.object(self.backend, "get") as get,
        ):
            with self.assertRaises(MemoryError):
                self.memory.list(limit=5, context=context)
            with self.assertRaises(MemoryError):
                self.memory.get("id", context=context)
        listing.assert_not_called()
        get.assert_not_called()


class RecallTests(unittest.TestCase):
    def source(self, content="Useful fact"):
        record = MemoryRecord("id", MemoryScope("default", "a"), content, "semantic")
        return Mock(search=Mock(return_value=(MemoryHit(record, 1.0),)))

    def test_memory_without_vault_freezes_once_through_tools(self):
        source = self.source()
        provider = FakeProvider(
            responses=[
                ModelResponse(
                    "", "fake", "fake", tool_calls=(ToolCall("count_words", {"text": "a b"}),)
                ),
                ModelResponse("done", "fake", "fake"),
            ]
        )
        result = TurnRunner(
            provider,
            create_builtin_registry(),
            context_builder=ContextBuilder(recall_source=source),
        ).run(ModelRequest.from_prompt("question"))
        self.assertEqual(result.status, RunStatus.COMPLETED)
        self.assertEqual(source.search.call_count, 1)
        self.assertIn("Useful fact", provider.requests[-1].messages[1].content)
        self.assertNotIn("Useful fact", result.messages[0].content)

    def test_memory_budget_and_mandatory_reservation(self):
        request = ModelRequest.from_prompt("question")
        bare = ContextBuilder().build(request).report.used_characters
        builder = ContextBuilder(recall_source=self.source("x" * 1000), max_characters=bare)
        prepared = builder.for_turn(request)
        result = prepared.build(request)
        self.assertEqual(result.report.memory_ids, ())
        self.assertEqual(result.report.used_characters, bare)
        roomy = ContextBuilder(recall_source=self.source()).for_turn(request)
        call = ToolCall("count_words", {"text": "a"})
        tools = ModelRequest(
            (Message("user", "question"), Message("assistant", "", tool_calls=(call,)))
        )
        # Reservation must ignore optional memory and remain identical to the bare builder.
        self.assertEqual(
            FeedbackBudget.prepare(roomy, tools, (call,)).allowances,
            FeedbackBudget.prepare(ContextBuilder(), tools, (call,)).allowances,
        )

    def test_expected_outage_continues_but_programming_error_surfaces(self):
        source = Mock(search=Mock(side_effect=MemoryUnavailable("secret")))
        result = ContextBuilder(recall_source=source).build(ModelRequest.from_prompt("q"))
        self.assertNotIn("secret", result.report.memory_error)
        source.search.side_effect = TypeError("bug")
        with self.assertRaises(TypeError):
            ContextBuilder(recall_source=source).build(ModelRequest.from_prompt("q"))


class InstalledSDKContractTests(unittest.TestCase):
    def test_real_in_memory_sdk_through_neutral_adapter(self):
        import importlib.util

        if importlib.util.find_spec("mem_base") is None:
            self.skipTest("optional mem-base SDK not installed")
        import importlib

        sdk = importlib.import_module("mem_base")
        errors = importlib.import_module("mem_base.errors")
        client = sdk.MemoryService(sdk.MemoryServiceConfig(backend="in_memory", backend_config={}))
        backend = MemBaseAdapter(
            client, scope_factory=sdk.MemoryScope, errors=(errors.MemoryError,)
        )
        with tempfile.TemporaryDirectory() as directory:
            memory = ProjectMemory(
                MemoryScope("test", "project"), backend, MemoryState(Path(directory) / "state")
            )
            try:
                result = memory.extract(
                    session(("I prefer concise answers.", "Understood.")), context=RunBudget(10)
                )
                self.assertEqual(result.status, "confirmed")
                records = memory.list(limit=5, context=RunBudget(10))
                self.assertTrue(records)
                record = records[0]
                self.assertEqual(record.sources[0].session_id, "a" * 32)
                memory.update(record.id, "Corrected preference.", context=RunBudget(10))
                self.assertEqual(
                    memory.get(record.id, context=RunBudget(10)).content, "Corrected preference."
                )
                memory.forget(record.id, context=RunBudget(10))
                self.assertIsNone(memory.get(record.id, context=RunBudget(10)))
            finally:
                memory.close()
