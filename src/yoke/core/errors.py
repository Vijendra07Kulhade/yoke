"""Safe operational errors shared by execution, adapters, context, and storage."""


class HarnessError(Exception):
    code = "execution_failed"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class ModelError(HarnessError):
    code = "model_error"


class ModelUnavailableError(ModelError):
    code = "provider_unavailable"


class ModelTimeoutError(ModelError):
    code = "request_timeout"


class ResponseLimitError(HarnessError):
    code = "response_too_large"


class ContextError(HarnessError):
    """Messages cannot form valid model input."""


class ContextBudgetError(ContextError):
    code = "context_budget"


class SessionError(HarnessError):
    code = "session_error"


class EventStoreError(HarnessError):
    code = "event_store_error"


class BackupError(HarnessError):
    code = "backup_error"


class ExecutionError(HarnessError):
    """A turn could not finish within its execution contract."""


class AgentLoopError(ExecutionError):
    code = "agent_limit"


class IterationLimitError(AgentLoopError):
    code = "iteration_limit"
