import unittest
from unittest.mock import MagicMock

from yoke.provider import ModelError, ModelRequest, ModelResponse, ResponseSource, TokenUsage
from yoke.observability.usage import UsageTracker, UsageTrackingProvider


def response(provider="fake", model="model", usage=None):
    return ModelResponse(content="answer", provider=provider, model=model, usage=usage)


class UsageTests(unittest.TestCase):
    def test_harness_cache_hit_does_not_count_original_usage_again(self):
        tracker = UsageTracker()
        tracker.record(response(usage=TokenUsage(10, 3)))
        tracker.record(
            ModelResponse(
                content="answer",
                provider="fake",
                model="model",
                usage=TokenUsage(10, 3),
                response_source=ResponseSource.CACHE,
            )
        )
        self.assertEqual(tracker.totals.responses, 2)
        self.assertEqual(tracker.totals.cache_hits, 1)
        self.assertEqual(tracker.totals.input_tokens, 10)
        self.assertEqual(tracker.totals.output_tokens, 3)
        self.assertEqual(tracker.by_model[("fake", "model")].cache_hits, 1)
        tracker.record(response(usage=TokenUsage(2, 1)))
        self.assertEqual(tracker.totals.cache_hits, 1)
        self.assertEqual(tracker.totals.input_tokens, 12)

    def test_cache_hit_without_usage_is_not_an_unknown_model_call(self):
        tracker = UsageTracker()
        tracker.record(
            ModelResponse(
                content="cached",
                model="model",
                provider="fake",
                response_source=ResponseSource.CACHE,
            )
        )
        self.assertEqual(tracker.totals.cache_hits, 1)
        self.assertEqual(tracker.totals.missing_input_responses, 0)
        self.assertEqual(tracker.totals.missing_output_responses, 0)
        self.assertEqual(tracker.totals.missing_cached_input_responses, 0)

    def test_provider_cached_input_is_a_subset_not_added_twice(self):
        tracker = UsageTracker()
        tracker.record(response(usage=TokenUsage(10, 3, cached_input_tokens=7)))
        tracker.record(response(usage=TokenUsage(5, 2, cached_input_tokens=0)))
        tracker.record(response())
        self.assertEqual(tracker.totals.input_tokens, 15)
        self.assertEqual(tracker.totals.output_tokens, 5)
        self.assertEqual(tracker.totals.cached_input_tokens, 7)
        self.assertEqual(tracker.totals.cache_hits, 0)
        self.assertEqual(tracker.totals.missing_cached_input_responses, 1)

    def test_accumulates_across_requests_and_models(self):
        tracker = UsageTracker()
        tracker.record(response(usage=TokenUsage(10, 3)))
        tracker.record(response(usage=TokenUsage(5, 2)))
        tracker.record(response("other", "model", TokenUsage(7, 4)))
        tracker.record(response("fake", "second", TokenUsage(2, 1)))
        self.assertEqual(tracker.totals.responses, 4)
        self.assertEqual(tracker.totals.input_tokens, 24)
        self.assertEqual(tracker.totals.output_tokens, 10)
        self.assertEqual(tracker.by_model[("fake", "model")].input_tokens, 15)
        self.assertEqual(tracker.by_model[("other", "model")].input_tokens, 7)
        self.assertEqual(tracker.by_model[("fake", "second")].input_tokens, 2)

    def test_missing_counts_are_explicit(self):
        tracker = UsageTracker()
        tracker.record(response())
        tracker.record(response(usage=TokenUsage(input_tokens=4)))
        tracker.record(response(usage=TokenUsage(output_tokens=0)))
        self.assertEqual(tracker.totals.responses, 3)
        self.assertEqual(tracker.totals.input_tokens, 4)
        self.assertEqual(tracker.totals.output_tokens, 0)
        self.assertEqual(tracker.totals.missing_input_responses, 2)
        self.assertEqual(tracker.totals.missing_output_responses, 2)

    def test_snapshots_do_not_change_after_more_requests(self):
        tracker = UsageTracker()
        tracker.record(response(usage=TokenUsage(1, 2)))
        totals = tracker.totals
        by_model = tracker.by_model
        tracker.record(response(usage=TokenUsage(3, 4)))
        self.assertEqual(totals.input_tokens, 1)
        self.assertEqual(by_model[("fake", "model")].output_tokens, 2)
        with self.assertRaises(TypeError):
            by_model[("fake", "model")] = tracker.totals

    def test_trackers_are_independent(self):
        tracker = UsageTracker()
        tracker.record(response(usage=TokenUsage(1, 1)))
        self.assertEqual(UsageTracker().totals.responses, 0)

    def test_wrapper_returns_original_response_and_records_once(self):
        tracker = UsageTracker()
        provider = MagicMock()
        original = response(usage=TokenUsage(8, 3))
        provider.complete.return_value = original
        tracked = UsageTrackingProvider(provider, tracker)
        self.assertIs(tracked.complete(ModelRequest.from_prompt("hello")), original)
        provider.complete.assert_called_once_with(ModelRequest.from_prompt("hello"))
        self.assertEqual(tracker.totals.responses, 1)
        self.assertEqual(tracker.totals.input_tokens, 8)

    def test_multiple_wrappers_can_share_accounting(self):
        tracker = UsageTracker()
        first, second = MagicMock(), MagicMock()
        first.complete.return_value = response(usage=TokenUsage(2, 1))
        second.complete.return_value = response("other", "other", TokenUsage(5, 2))
        UsageTrackingProvider(first, tracker).complete(ModelRequest.from_prompt("first"))
        UsageTrackingProvider(second, tracker).complete(ModelRequest.from_prompt("second"))
        self.assertEqual(tracker.totals.input_tokens, 7)
        self.assertEqual(len(tracker.by_model), 2)

    def test_failed_calls_propagate_without_inventing_usage(self):
        tracker = UsageTracker()
        provider = MagicMock()
        provider.complete.side_effect = ModelError("failed")
        with self.assertRaisesRegex(ModelError, "failed"):
            UsageTrackingProvider(provider, tracker).complete(ModelRequest.from_prompt("hello"))
        self.assertEqual(tracker.totals.responses, 0)
        self.assertEqual(dict(tracker.by_model), {})
