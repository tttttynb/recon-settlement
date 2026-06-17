"""Multi-pass orchestrator — progressive filtering matching pipeline."""

import logging
from typing import Any

from recon.matching.base import MatchResult
from recon.matching.exact import ExactMatcher
from recon.matching.fuzzy import FuzzyMatcher
from recon.rules.dsl import MatchingConfig, PassConfig, BlockingKey

logger = logging.getLogger(__name__)


class MultiPassOrchestrator:
    """
    Orchestrates sequential matching passes.

    Each pass takes remaining unmatched transactions from both sources.
    Matched pairs are removed from the pool, reducing search space
    for subsequent passes.

    Pass order:
      1. Exact match (100% confidence) — unambiguous
      2. High-confidence fuzzy (>= 85%) — tight tolerances
      3. Low-confidence fuzzy (>= 60%) — wide tolerances
    """

    def __init__(self, matching_config: MatchingConfig):
        self.config = matching_config
        self.passes = matching_config.passes
        self.blocking_keys = (
            matching_config.blocking.keys
            if matching_config.blocking.enabled
            else None
        )

    def execute(
        self,
        transactions_a: list[dict[str, Any]],
        transactions_b: list[dict[str, Any]],
    ) -> tuple[list[MatchResult], list[dict], list[dict]]:
        """
        Run all matching passes.

        Returns:
            - All matched pairs (across all passes)
            - Remaining unmatched A transactions
            - Remaining unmatched B transactions
        """
        all_matches: list[MatchResult] = []
        remaining_a = list(transactions_a)
        remaining_b = list(transactions_b)

        initial_a = len(remaining_a)
        initial_b = len(remaining_b)

        for pass_config in self.passes:
            if not remaining_a or not remaining_b:
                break

            logger.info(
                "Running pass '%s' (strategy=%s): %d A × %d B candidates",
                pass_config.name, pass_config.strategy,
                len(remaining_a), len(remaining_b),
            )

            if pass_config.strategy == "exact":
                matcher = ExactMatcher()
                matches = matcher.match(remaining_a, remaining_b, pass_config)
            elif pass_config.strategy == "fuzzy":
                matcher = FuzzyMatcher()
                matches = matcher.match(
                    remaining_a, remaining_b, pass_config,
                    blocking_keys=self.blocking_keys,
                )
            else:
                logger.warning("Unknown match strategy: %s", pass_config.strategy)
                continue

            all_matches.extend(matches)

            # Remove matched from remaining pools
            matched_a_ids = {m.transaction_a_id for m in matches}
            matched_b_ids = {m.transaction_b_id for m in matches}
            remaining_a = [t for t in remaining_a if t.get("id") not in matched_a_ids]
            remaining_b = [t for t in remaining_b if t.get("id") not in matched_b_ids]

            logger.info(
                "Pass '%s' result: %d matched, %d remaining A, %d remaining B",
                pass_config.name, len(matches), len(remaining_a), len(remaining_b),
            )

        total_matched = len(all_matches)
        logger.info(
            "Multi-pass complete: %d total matches (%.1f%% A matched, %.1f%% B matched)",
            total_matched,
            (1 - len(remaining_a) / initial_a) * 100 if initial_a else 0,
            (1 - len(remaining_b) / initial_b) * 100 if initial_b else 0,
        )

        return all_matches, remaining_a, remaining_b
