"""Select an adapter without coupling callers to its implementation."""

from collections.abc import Callable, Mapping
from types import MappingProxyType

from yoke.app.config import Settings
from yoke.core.contracts import ModelProvider
from yoke.providers.ollama import OllamaProvider
from yoke.providers.gateway import GatewayProvider

ProviderFactory = Callable[[Settings], ModelProvider]
_BUILTIN_PROVIDERS: Mapping[str, ProviderFactory] = MappingProxyType(
    {"ollama": OllamaProvider, "gateway": GatewayProvider}
)


def create_provider(
    settings: Settings, *, providers: Mapping[str, ProviderFactory] | None = None
) -> ModelProvider:
    """Select from built-ins, or an explicit replacement mapping owned by the caller."""
    available = _BUILTIN_PROVIDERS if providers is None else providers
    factory = available.get(settings.provider)
    if factory is None:
        raise ValueError(
            "Unsupported MODEL_PROVIDER. Available providers: " + ", ".join(sorted(available))
        )
    return factory(settings)
