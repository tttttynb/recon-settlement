"""Exact matcher — hash-join on unique identifiers."""

import logging
from collections import defaultdict
from typing import Any

from recon.matching.base import BaseMatcher, MatchResult
from recon.rules.dsl import PassConfig

logger = logging.getLogger(__name__)


class ExactMatcher(BaseMatcher):
    """
    Exact match by unique identifier fields.

    Strategy: Build a hash index per match field for source B,
    then probe each source A transaction. First field match wins.
    """

    def match(
        self,
        transactions_a: list[dict[str, Any]],
        transactions_b: list[dict[str, Any]],
        config: PassConfig,
        **kwargs,
    ) -> list[MatchResult]:
        match_fields = config.match_fields or ["transaction_id", "reference_number"]

        # Build indexes for each match field from source B
        indexes: dict[str, dict[str, list[dict]]] = {}
        for field in match_fields:
            indexes[field] = defaultdict(list)
            for tx in transactions_b:
                value = tx.get(field)
                if value is not None and str(value).strip():
                    key = str(value).strip().upper()
                    indexes[field][key].append(tx)

        results = []
        matched_b_keys: set[str] = set()  # Track by (field, value) to avoid dupes
        matched_b_ids: set = set()

        for tx_a in transactions_a:
            for field in match_fields:
                value = tx_a.get(field)
                if value is None or str(value).strip() == "":
                    continue
                key = str(value).strip().upper()

                candidates = indexes[field].get(key, [])
                # Filter already-matched B transactions
                candidates = [c for c in candidates if id(c) not in matched_b_ids]

                if candidates:
                    best = candidates[0]
                    if len(candidates) > 1:
                        logger.debug(
                            "Multiple B transactions match %s='%s', using first",
                            field, key,
                        )

                    results.append(MatchResult(
                        transaction_a_id=tx_a.get("id"),
                        transaction_b_id=best.get("id"),
                        confidence=1.0,
                        match_pass="exact",
                        score_components={
                            "match_field": field,
                            "match_value": key,
                        },
                        transaction_a_data=tx_a,
                        transaction_b_data=best,
                    ))
                    matched_b_ids.add(id(best))
                    matched_b_keys.add(f"{field}:{key}")
                    break  # First field match wins, move to next A

        logger.info(
            "Exact match: %d pairs found (%d A, %d B candidates)",
            len(results), len(transactions_a), len(transactions_b),
        )
        return results
