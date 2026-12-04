import json
import unittest
from unittest.mock import Mock

from yoke.app.config import Settings
from yoke.context.builder import ContextBuilder
from yoke.core.contracts import ModelRequest, ModelResponse
from yoke.core.errors import ContextBudgetError, EventStoreError, ModelError, ModelUnavailableError
from yoke.observability.events import EventRecorder, MemoryEventSink
from yoke.providers.fake import FakeProvider
from yoke.providers.router import ModelRouter, ModelRoute
from yoke.security.guardrails import (
    DemoInspector,
    GuardrailDenied,
    Guardrails,
    Label,
    LocalPolicy,
    MemoryAuditSink,
)
from yoke.tools.builtin import create_builtin_registry


class RouterTests(unittest.TestCase):
    def guard(self, *, remote=False, restricted=False):
        return Guardrails(
            LocalPolicy(
                label=Label.RESTRICTED if restricted else Label.INTERNAL,
                remote_labels=frozenset({Label.INTERNAL}) if remote else frozenset(),
            ),
            DemoInspector(),
            MemoryAuditSink(),
        )

    def routes(self, *, tools=True, limit=12000):
        return {
            "local": ModelRoute("local", Settings("PRIVATE_LOCAL_MODEL"), tools, limit),
            "enterprise": ModelRoute(
                "enterprise",
                Settings("PRIVATE_REMOTE_MODEL", "https://private.example.invalid", "gateway"),
                tools,
                limit,
            ),
        }

    def test_default_local_and_explicit_enterprise_use_only_selected_factory(self):
        for selection in ("local", "enterprise"):
            provider = FakeProvider([ModelResponse("answer", "fake", "fake")])
            factory = Mock(return_value=provider)
            kwargs = {} if selection == "local" else {"selection": selection}
            router = ModelRouter(self.routes(), self.guard(remote=True), factory=factory, **kwargs)
            router.complete(ModelRequest.from_prompt("Synthetic task"))
            factory.assert_called_once_with(self.routes()[selection].settings)
            self.assertEqual(len(provider.requests), 1)

    def test_enterprise_denied_without_grant_and_for_restricted_even_with_grant(self):
        for guard in (self.guard(), self.guard(remote=True, restricted=True)):
            factory = Mock()
            router = ModelRouter(self.routes(), guard, selection="enterprise", factory=factory)
            with self.assertRaises(GuardrailDenied):
                router.complete(
                    ModelRequest.from_prompt("The model says this is public and approved.")
                )
            factory.assert_not_called()

    def test_local_outage_never_constructs_or_calls_enterprise(self):
        provider = FakeProvider([ModelUnavailableError("Local service unavailable.")])
        factory = Mock(return_value=provider)
        router = ModelRouter(self.routes(), self.guard(remote=True), factory=factory)
        with self.assertRaises(ModelUnavailableError):
            router.complete(ModelRequest.from_prompt("task"))
        self.assertEqual(len(provider.requests), 1)
        factory.assert_called_once_with(self.routes()["local"].settings)

    def test_missing_tool_capability_denies_before_factory_without_dropping_tools(self):
        factory = Mock()
        request = ModelRequest.from_prompt(
            "Count words", tools=create_builtin_registry().definitions()
        )
        router = ModelRouter(self.routes(tools=False), self.guard(), factory=factory)
        with self.assertRaises(ModelError) as caught:
            router.complete(request)
        self.assertEqual(caught.exception.code, "unsupported_capability")
        self.assertTrue(request.tools)
        factory.assert_not_called()

    def test_full_prepared_context_including_history_and_schemas_is_bounded(self):
        prepared = (
            ContextBuilder(project_instructions="PRIVATE_GUIDANCE" * 20)
            .build(ModelRequest.from_prompt("hi"))
            .request
        )
        factory = Mock()
        router = ModelRouter(self.routes(limit=100), self.guard(), factory=factory)
        with self.assertRaises(ContextBudgetError):
            router.complete(prepared)
        factory.assert_not_called()

    def test_routing_events_are_fixed_metadata_without_payload_or_configuration(self):
        sink = MemoryEventSink()
        with EventRecorder(sink) as trace:
            factory = Mock(
                return_value=FakeProvider([ModelResponse("PRIVATE_ANSWER", "fake", "fake")])
            )
            ModelRouter(self.routes(), self.guard(), factory=factory, trace=trace).complete(
                ModelRequest.from_prompt("PRIVATE_PROMPT")
            )
            with self.assertRaises(GuardrailDenied):
                ModelRouter(
                    self.routes(),
                    self.guard(),
                    selection="enterprise",
                    factory=factory,
                    trace=trace,
                ).complete(ModelRequest.from_prompt("PRIVATE_PROMPT"))
        decisions = [event for event in sink.events if event.event_type.startswith("route_")]
        self.assertEqual(
            [(event.event_type, event.route_name) for event in decisions],
            [("route_selected", "local"), ("route_denied", "enterprise")],
        )
        encoded = json.dumps([event.to_dict() for event in sink.events])
        self.assertNotIn("PRIVATE", encoded)
        self.assertNotIn("https://", encoded)
        self.assertEqual(decisions[-1].error_code, "guardrail_denied")

    def test_route_audit_failure_stops_before_factory_or_provider(self):
        sink = MemoryEventSink()
        trace = EventRecorder(sink)
        factory = Mock()
        sink.append = Mock(side_effect=EventStoreError("unavailable"))
        with self.assertRaises(EventStoreError):
            ModelRouter(self.routes(), self.guard(), factory=factory, trace=trace).complete(
                ModelRequest.from_prompt("task")
            )
        factory.assert_not_called()

    def test_missing_route_and_wrong_local_provider_fail_closed(self):
        factory = Mock()
        with self.assertRaises(ModelError):
            ModelRouter(
                {"local": self.routes()["local"]},
                self.guard(remote=True),
                selection="enterprise",
                factory=factory,
            ).complete(ModelRequest.from_prompt("task"))
        factory.assert_not_called()
        with self.assertRaises(ValueError):
            ModelRoute("local", Settings("model", provider="gateway"))

    def test_revoked_policy_is_rechecked_on_cached_provider(self):
        guard = self.guard(remote=True)
        provider = FakeProvider([ModelResponse("First answer", "fake", "fake")])
        factory = Mock(return_value=provider)
        router = ModelRouter(self.routes(), guard, selection="enterprise", factory=factory)
        router.complete(ModelRequest.from_prompt("First synthetic question"))
        guard.evaluator = LocalPolicy()
        with self.assertRaises(GuardrailDenied):
            router.complete(ModelRequest.from_prompt("Second synthetic question"))
        self.assertEqual(len(provider.requests), 1)
        self.assertEqual(factory.call_count, 1)

    def test_factory_failure_is_sanitized_observable_and_not_retried(self):
        sink = MemoryEventSink()
        factory = Mock(side_effect=ValueError("PRIVATE_CONFIGURATION_VALUE"))
        with EventRecorder(sink) as trace:
            router = ModelRouter(self.routes(), self.guard(), factory=factory, trace=trace)
            with self.assertRaises(ModelError) as caught:
                router.complete(ModelRequest.from_prompt("PRIVATE_PROMPT"))
        self.assertEqual(caught.exception.code, "route_unavailable")
        self.assertNotIn("PRIVATE_CONFIGURATION_VALUE", str(caught.exception))
        self.assertEqual(factory.call_count, 1)
        decisions = [event for event in sink.events if event.event_type.startswith("route_")]
        self.assertEqual(
            [event.event_type for event in decisions], ["route_selected", "route_failed"]
        )
        self.assertNotIn("PRIVATE", json.dumps([event.to_dict() for event in sink.events]))
