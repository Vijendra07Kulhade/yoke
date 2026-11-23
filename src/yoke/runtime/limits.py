"""Cooperative elapsed-time budgets, separate from socket inactivity timeouts."""

import math
import time
from collections.abc import Callable

from yoke.core.errors import ExecutionError


def validate_timeout(timeout: float) -> None:
    if type(timeout) not in {int, float} or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Run timeout must be a positive finite number of seconds.")


class RunBudget:
    def __init__(
        self,
        timeout: float,
        *,
        monotonic: Callable[[], float] = time.perf_counter,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> None:
        validate_timeout(timeout)
        self._clock = monotonic
        self._cancelled = cancelled
        self._deadline = monotonic() + timeout

    def check(self) -> None:
        self.remaining()

    def remaining(self) -> float:
        if self._cancelled():
            raise ExecutionError("Cancelled.", code="cancelled")
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            raise ExecutionError(
                "Turn deadline exceeded; no further work was started.", code="run_deadline"
            )
        return remaining
