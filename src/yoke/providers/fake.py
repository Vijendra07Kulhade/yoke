"""Scripted offline provider for tests and smoke checks; never contacts a model."""

from yoke.core.contracts import ExecutionContext

from collections import deque
from collections.abc import Iterable

from yoke.core.contracts import ModelRequest, ModelResponse
from yoke.core.errors import ModelError


class FakeProvider:
    """Return scripted responses/errors in order and retain requests for assertions.

    Responses are already normalized test fixtures. This fake does not emulate
    inference or capabilities, estimate usage, or get selected by the default CLI.
    Recorded requests stay in memory and can contain test prompts; use synthetic data.
    """

    def __init__(self, responses: Iterable[ModelResponse | ModelError]) -> None:
        self._responses = deque(responses)
        self._requests: list[ModelRequest] = []

    @property
    def requests(self) -> tuple[ModelRequest, ...]:
        return tuple(self._requests)

    def complete(
        self, request: ModelRequest, *, context: ExecutionContext | None = None
    ) -> ModelResponse:
        if context is not None:
            context.check()
        self._requests.append(request)
        if not self._responses:
            raise ModelError("Fake provider has no scripted responses left.")
        response = self._responses.popleft()
        if isinstance(response, ModelError):
            raise response
        return response
