"""DAG workflow engine type definitions."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional


class StageStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    PAUSED = "paused"


class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"


@dataclass(frozen=True)
class RetryPolicy:
    """Configuration for stage retry behavior."""
    max_retries: int = 3
    base_delay_seconds: float = 2.0
    max_delay_seconds: float = 300.0
    multiplier: float = 2.0
    jitter: bool = True


@dataclass
class StageHooks:
    """Lifecycle hooks for a stage."""
    on_before: Optional[Callable] = None
    on_start: Optional[Callable] = None
    on_complete: Optional[Callable] = None
    on_error: Optional[Callable] = None
    on_retry: Optional[Callable] = None


@dataclass
class StageContext:
    """Immutable context passed to each stage handler during execution."""
    workflow_id: int
    stage_id: int
    stage_name: str
    config: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


@dataclass
class StageDefinition:
    """Blueprint for a stage node in the DAG."""
    name: str
    handler: Callable[..., Any]
    dependencies: list[str] = field(default_factory=list)
    retry_policy: RetryPolicy = field(default_factory=RetryPolicy)
    hooks: StageHooks = field(default_factory=StageHooks)
    config: dict = field(default_factory=dict)
    timeout_seconds: Optional[int] = None
    stage_type: str = "generic"


@dataclass
class DAGDefinition:
    """Complete DAG blueprint for a workflow."""
    name: str
    stages: dict[str, StageDefinition] = field(default_factory=dict)
    max_parallel: int = 4
    halt_on_stage_failure: bool = True
    description: str = ""

    def add_stage(self, stage: StageDefinition):
        self.stages[stage.name] = stage

    def get_stage_names(self) -> list[str]:
        return list(self.stages.keys())
