"""Compatibility imports for Yoke's provider-neutral contracts and provider errors."""

from yoke.core.contracts import FinishReason as FinishReason
from yoke.core.contracts import Message as Message
from yoke.core.contracts import ModelProvider as ModelProvider
from yoke.core.contracts import ModelRequest as ModelRequest
from yoke.core.contracts import ModelResponse as ModelResponse
from yoke.core.contracts import ResponseSource as ResponseSource
from yoke.core.contracts import TokenUsage as TokenUsage
from yoke.core.contracts import ToolCall as ToolCall
from yoke.core.contracts import ToolDefinition as ToolDefinition
from yoke.core.errors import ModelError as ModelError
from yoke.core.errors import ModelTimeoutError as ModelTimeoutError
from yoke.core.errors import ModelUnavailableError as ModelUnavailableError
