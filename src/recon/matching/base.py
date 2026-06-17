"""Base matcher interface and MatchResult."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class MatchResult:
    """A single matched pair of transactions."""
    transaction_a_id: Any
    transaction_b_id: Any
    confidence: float
    match_pass: str  # 'exact', 'high_confidence_fuzzy', 'low_confidence_fuzzy'
    score_components: dict = field(default_factory=dict)

    # Transaction data (for report generation)
    transaction_a_data: Optional[dict] = None
    transaction_b_data: Optional[dict] = None

    @property
    def is_exact(self) -> bool:
        return self.confidence >= 1.0

    @property
    def is_high_confidence(self) -> bool:
        return self.confidence >= 0.85


class BaseMatcher(ABC):
    """Abstract base for matching strategies."""

    @abstractmethod
    def match(
        self,
        transactions_a: list[dict[str, Any]],
        transactions_b: list[dict[str, Any]],
        config: Any,
        **kwargs,
    ) -> list[MatchResult]:
        """Run matching and return matched pairs."""
        ...
