"""Fuzzy matcher — weighted scoring with blocking optimization."""

import logging
from typing import Any

from recon.matching.base import BaseMatcher, MatchResult
from recon.matching.scoring import ConfidenceScorer
from recon.matching.blocking import BlockingKeyGenerator
from recon.rules.dsl import PassConfig, BlockingKey

logger = logging.getLogger(__name__)


class FuzzyMatcher(BaseMatcher):
    """
    Fuzzy matching with configurable weighted scoring dimensions.

    Uses blocking keys to reduce the candidate search space,
    then scores each candidate pair and keeps the best match
    above the confidence threshold.
    """

    def match(
        self,
        transactions_a: list[dict[str, Any]],
        transactions_b: list[dict[str, Any]],
        config: PassConfig,
        blocking_keys: list[BlockingKey] | None = None,
        **kwargs,
    ) -> list[MatchResult]:
        min_confidence = config.min_confidence
        dimensions = config.dimensions

        # Build blocking index for B transactions
        if blocking_keys:
            b_blocks = BlockingKeyGenerator.build_index(transactions_b, blocking_keys)
        else:
            b_blocks = {"default": list(transactions_b)}

        results: list[MatchResult] = []
        matched_b_ids: set = set()

        for tx_a in transactions_a:
            # Determine which blocks to search
            if blocking_keys:
                block_key = BlockingKeyGenerator.generate(tx_a, blocking_keys)
                candidates = b_blocks.get(block_key, [])
            else:
                candidates = b_blocks.get("default", [])

            # Filter by amount tolerance (fast pre-filter)
            if "amount" in dimensions:
                tolerance = dimensions["amount"].get("tolerance", 1.0)
                amount_a = float(tx_a.get("amount") or 0)
                candidates = [
                    c for c in candidates
                    if abs(float(c.get("amount") or 0) - amount_a) <= tolerance * 10
                ]

            # Filter by date proximity (fast pre-filter)
            if "date" in dimensions:
                tol_days = dimensions["date"].get("tolerance_days", 5)
                candidates = self._date_prefilter(tx_a, candidates, tol_days * 5)

            # Remove already matched
            candidates = [c for c in candidates if id(c) not in matched_b_ids]

            if not candidates:
                continue

            # Score all candidates
            best_match = None
            best_score = 0.0
            best_components = {}

            for tx_b in candidates:
                score, components = ConfidenceScorer.compute_score(
                    tx_a, tx_b, dimensions
                )
                if score > best_score:
                    best_score = score
                    best_match = tx_b
                    best_components = components

            if best_match and best_score >= min_confidence:
                results.append(MatchResult(
                    transaction_a_id=tx_a.get("id"),
                    transaction_b_id=best_match.get("id"),
                    confidence=best_score,
                    match_pass=config.name,
                    score_components=best_components,
                    transaction_a_data=tx_a,
                    transaction_b_data=best_match,
                ))
                matched_b_ids.add(id(best_match))

        logger.info(
            "Fuzzy match '%s': %d pairs found (threshold=%.2f)",
            config.name, len(results), min_confidence,
        )
        return results

    @staticmethod
    def _date_prefilter(
        tx_a: dict,
        candidates: list[dict],
        max_abs_days: int,
    ) -> list[dict]:
        """Quick date range filter."""
        from recon.matching.scoring import ConfidenceScorer

        result = []
        for c in candidates:
            diff = ConfidenceScorer._date_diff_days(
                tx_a.get("transaction_date"),
                c.get("transaction_date"),
            )
            if diff is None or diff <= max_abs_days:
                result.append(c)
        return result
