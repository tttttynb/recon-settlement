"""Abstract base class for pipeline stages."""

from abc import ABC, abstractmethod
from typing import Any

from recon.engine.types import StageContext


class BaseStage(ABC):
    """Base class for pipeline stage implementations."""

    def __init__(self, name: str = ""):
        self.name = name or self.__class__.__name__

    @abstractmethod
    def execute(self, context: StageContext) -> dict[str, Any]:
        """Execute the stage's business logic. Returns result metadata."""
        ...

    def __call__(self, context: StageContext) -> dict[str, Any]:
        return self.execute(context)
