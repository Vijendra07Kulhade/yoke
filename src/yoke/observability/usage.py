"""Account for normalized usage and cache provenance across model calls.

ModelProvider owns response normalization. This layer consumes its ModelResponse,
using explicit provenance to distinguish a provider call from a cache replay.
The cache-serving component must mark replays; missing usage never implies a hit.
"""

from yoke.core.contracts import ExecutionContext

from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from yoke.core.contracts import ModelProvider, ModelRequest, ModelResponse, ResponseSource


@dataclass(frozen=True)
class UsageTotals:
    """Sums of reported counts, with explicit gaps rather than estimated totals."""

    responses: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    missing_input_responses: int = 0
    missing_output_responses: int = 0
    cached_input_tokens: int = 0
    missing_cached_input_responses: int = 0
    cache_hits: int = 0


class UsageTracker:
    """Own accounting for one run; may be shared across synchronous providers.

    Records only successful responses, never prompts or response content. Returned
    totals and per-model mappings are immutable snapshots. Not thread-safe or persistent.
    """

    def __init__(self) -> None:
        self._totals = UsageTotals()
        self._by_model: dict[tuple[str, str], UsageTotals] = {}

    @property
    def totals(self) -> UsageTotals:
        return self._totals

    @property
    def by_model(self) -> Mapping[tuple[str, str], UsageTotals]:
        return MappingProxyType(dict(self._by_model))

    def record(self, response: ModelResponse) -> None:
        key = (response.provider, response.model)
        self._totals = _accumulate(self._totals, response)
        self._by_model[key] = _accumulate(self._by_model.get(key, UsageTotals()), response)


class UsageTrackingProvider:
    """A ModelProvider wrapper: record each returned response exactly once."""

    def __init__(self, provider: ModelProvider, tracker: UsageTracker) -> None:
        self._provider = provider
        self._tracker = tracker

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        response = (
            self._provider.complete(request)
            if context is None
            else self._provider.complete(request, context=context)
        )
        self._tracker.record(response)
        return response


def _accumulate(totals: UsageTotals, response: ModelResponse) -> UsageTotals:
    if response.response_source == ResponseSource.CACHE:
        # Historical usage on a replay belongs to the original provider call.
        return replace(totals, responses=totals.responses + 1, cache_hits=totals.cache_hits + 1)
    usage = response.usage
    input_tokens = usage.input_tokens if usage is not None else None
    output_tokens = usage.output_tokens if usage is not None else None
    cached_input_tokens = usage.cached_input_tokens if usage is not None else None
    return UsageTotals(
        responses=totals.responses + 1,
        input_tokens=totals.input_tokens + (input_tokens if input_tokens is not None else 0),
        output_tokens=totals.output_tokens + (output_tokens if output_tokens is not None else 0),
        missing_input_responses=totals.missing_input_responses + int(input_tokens is None),
        missing_output_responses=totals.missing_output_responses + int(output_tokens is None),
        cached_input_tokens=totals.cached_input_tokens
        + (cached_input_tokens if cached_input_tokens is not None else 0),
        missing_cached_input_responses=totals.missing_cached_input_responses
        + int(cached_input_tokens is None),
        cache_hits=totals.cache_hits,
    )
