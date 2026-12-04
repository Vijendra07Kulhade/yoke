"""Deterministic explicit routing with no automatic retry or fallback."""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from yoke.app.config import Settings
from yoke.core.contracts import ExecutionContext, ModelProvider, ModelRequest, ModelResponse
from yoke.core.errors import ContextBudgetError, HarnessError, ModelError
from yoke.observability.events import EventRecorder
from yoke.providers.factory import ProviderFactory, create_provider
from yoke.security.guardrails import GuardedProvider, Guardrails


@dataclass(frozen=True)
class ModelRoute:
    name: str
    settings: Settings
    supports_tools: bool = False
    max_context_characters: int = 12000

    def __post_init__(self) -> None:
        if (
            self.name not in {"local", "enterprise"}
            or (self.name == "local") != (self.settings.provider == "ollama")
            or type(self.supports_tools) is not bool
            or type(self.max_context_characters) is not int
            or self.max_context_characters < 1
        ):
            raise ValueError("Invalid route name, provider locality, or capabilities.")


class ModelRouter:
    def __init__(
        self,
        routes: Mapping[str, ModelRoute],
        guard: Guardrails,
        *,
        selection: str = "local",
        factory: ProviderFactory = create_provider,
        trace: EventRecorder | None = None,
    ) -> None:
        if selection not in {"local", "enterprise"} or any(
            not isinstance(route, ModelRoute) or name != route.name
            for name, route in routes.items()
        ):
            raise ValueError("Routes require explicit local/enterprise configuration.")
        self._routes = MappingProxyType(dict(routes))
        self._selection = selection
        self._guard, self._factory, self._trace = guard, factory, trace
        self._provider: ModelProvider | None = None

    def _event(self, *, error: BaseException | None = None, failed: bool = False) -> None:
        if self._trace is not None:
            self._trace.routing_decided(self._selection, error=error, failed=failed)

    def check_route(self, *, requires_tools: bool = False) -> ModelRoute:
        """Early host preflight; no factory call and no success claim about dispatch."""
        try:
            route = self._routes.get(self._selection)
            if route is None:
                raise ModelError(
                    "Selected model route is not configured.", code="route_unavailable"
                )
            self._guard.check("egress", provider=route.settings.provider)
            if requires_tools and not route.supports_tools:
                raise ModelError(
                    "Selected route lacks required tool capability.", code="unsupported_capability"
                )
            return route
        except HarnessError as error:
            self._event(error=error)
            raise

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        if context is not None:
            context.check()
        requires_tools = bool(request.tools) or any(
            message.tool_calls or message.role == "tool" for message in request.messages
        )
        route = self.check_route(requires_tools=requires_tools)
        try:
            if request.normalized_characters > route.max_context_characters:
                raise ContextBudgetError(
                    "Assembled context exceeds the selected route's configured character limit."
                )
        except HarnessError as error:
            self._event(error=error)
            raise
        # Audit must succeed before constructing or invoking the selected adapter.
        self._event()
        if context is not None:
            context.check()
        try:
            if self._provider is None:
                try:
                    raw = self._factory(route.settings)
                except Exception:
                    raise ModelError(
                        "Selected route provider could not be initialized; check model, endpoint and credential configuration.",
                        code="route_unavailable",
                    ) from None
                self._provider = GuardedProvider(raw, self._guard, route.settings.provider)
            return (
                self._provider.complete(request)
                if context is None
                else self._provider.complete(request, context=context)
            )
        except HarnessError as error:
            self._event(error=error, failed=True)
            raise
        except Exception:
            failure = ModelError("Selected route provider failed; no fallback was attempted.")
            self._event(error=failure, failed=True)
            raise failure from None
