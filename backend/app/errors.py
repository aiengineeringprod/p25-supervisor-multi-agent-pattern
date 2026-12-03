"""Domain errors carry an HTTP status and a stable, machine-readable code."""


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class WorkerError(Exception):
    """A worker attempt failed. `transient` attempts may be retried; `reason` is the terminal reason if they are not."""

    def __init__(self, code: str, message: str, *, transient: bool, reason: str = "dependency_failed"):
        super().__init__(message)
        self.code = code
        self.message = message
        self.transient = transient
        self.reason = reason


class DependencyError(Exception):
    """The model provider failed. `code` is one of the DEPENDENCY_* codes."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
