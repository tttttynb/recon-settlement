"""Engine-specific exceptions."""


class EngineError(Exception):
    """Base exception for engine errors."""
    pass


class StageError(EngineError):
    """Raised when a stage execution fails."""

    def __init__(self, stage_name: str, original_error: Exception):
        self.stage_name = stage_name
        self.original_error = original_error
        super().__init__(f"Stage '{stage_name}' failed: {original_error}")


class RetryExhaustedError(StageError):
    """Raised when all retry attempts for a stage have been exhausted."""

    def __init__(self, stage_name: str, attempts: int, original_error: Exception):
        self.attempts = attempts
        super().__init__(stage_name, original_error)
        self.args = (
            f"Stage '{stage_name}' failed after {attempts} attempts: {original_error}",
        )


class DAGValidationError(EngineError):
    """Raised when the DAG definition is invalid."""
    pass


class WorkflowNotFoundError(EngineError):
    """Raised when a workflow is not found."""
    pass
