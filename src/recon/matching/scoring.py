"""Confidence scoring for fuzzy matching."""

import logging
from datetime import datetime, date
from typing import Any

logger = logging.getLogger(__name__)


class ConfidenceScorer:
    """Calculates confidence scores for potential transaction pairs."""

    @classmethod
    def compute_score(
        cls,
        tx_a: dict[str, Any],
        tx_b: dict[str, Any],
        dimensions: dict[str, dict],
    ) -> tuple[float, dict]:
        """
        Compute weighted confidence score.

        dimensions example:
        {
            "amount": {"tolerance": 0.01, "weight": 0.4},
            "date": {"tolerance_days": 2, "weight": 0.3},
            "name": {"algorithm": "jaro_winkler", "threshold": 0.90, "weight": 0.3},
        }
        """
        components = {}
        total_weight = 0.0
        total_score = 0.0

        # Amount dimension
        if "amount" in dimensions:
            dim = dimensions["amount"]
            weight = dim.get("weight", 0.0)
            tolerance = dim.get("tolerance", 0.01)
            amount_a = tx_a.get("amount") or 0.0
            amount_b = tx_b.get("amount") or 0.0

            diff = abs(float(amount_a) - float(amount_b))
            if tolerance > 0:
                score = max(0.0, 1.0 - diff / tolerance)
            else:
                score = 1.0 if diff == 0 else 0.0

            components["amount"] = {
                "diff": diff,
                "score": score,
                "weight": weight,
            }
            total_score += weight * score
            total_weight += weight

        # Date dimension
        if "date" in dimensions:
            dim = dimensions["date"]
            weight = dim.get("weight", 0.0)
            tolerance_days = dim.get("tolerance_days", 2)

            date_a_str = tx_a.get("transaction_date")
            date_b_str = tx_b.get("transaction_date")

            day_diff = cls._date_diff_days(date_a_str, date_b_str)
            if day_diff is not None and tolerance_days > 0:
                score = max(0.0, 1.0 - day_diff / tolerance_days)
            elif day_diff == 0:
                score = 1.0
            else:
                score = 0.0

            components["date"] = {
                "diff_days": day_diff,
                "score": score,
                "weight": weight,
            }
            total_score += weight * score
            total_weight += weight

        # Name dimension
        if "name" in dimensions:
            dim = dimensions["name"]
            weight = dim.get("weight", 0.0)
            algorithm = dim.get("algorithm", "jaro_winkler")

            name_a = str(tx_a.get("entity_name") or "")
            name_b = str(tx_b.get("entity_name") or "")

            similarity = cls._string_similarity(name_a, name_b, algorithm)
            components["name"] = {
                "similarity": similarity,
                "score": similarity,
                "weight": weight,
            }
            total_score += weight * similarity
            total_weight += weight

        # Normalize if weights don't sum to 1
        if total_weight > 0:
            total_score = total_score / total_weight

        return total_score, components

    @staticmethod
    def _date_diff_days(date_a: Any, date_b: Any) -> int | None:
        """Calculate absolute day difference between two date values."""
        if date_a is None or date_b is None:
            return None

        a = ConfidenceScorer._to_date(date_a)
        b = ConfidenceScorer._to_date(date_b)

        if a is None or b is None:
            return None

        return abs((a - b).days)

    @staticmethod
    def _to_date(value: Any) -> date | None:
        """Convert various date representations to a date object."""
        if isinstance(value, date):
            return value
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, str):
            for fmt in ["%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%d/%m/%Y", "%m/%d/%Y"]:
                try:
                    return datetime.strptime(value.strip(), fmt).date()
                except ValueError:
                    continue
        return None

    @staticmethod
    def _string_similarity(s1: str, s2: str, algorithm: str = "jaro_winkler") -> float:
        """Calculate string similarity."""
        if not s1 or not s2:
            return 0.0

        s1 = s1.upper().strip()
        s2 = s2.upper().strip()

        if s1 == s2:
            return 1.0

        try:
            from rapidfuzz import fuzz, distance as rf_distance

            if algorithm == "levenshtein":
                return 1.0 - rf_distance.Levenshtein.normalized_distance(s1, s2)
            elif algorithm == "jaro_winkler":
                return fuzz.WRatio(s1, s2) / 100.0
            elif algorithm == "ratio":
                return fuzz.ratio(s1, s2) / 100.0
            else:
                return fuzz.WRatio(s1, s2) / 100.0
        except ImportError:
            # Fallback: simple Levenshtein
            return ConfidenceScorer._simple_levenshtein_similarity(s1, s2)

    @staticmethod
    def _simple_levenshtein_similarity(s1: str, s2: str) -> float:
        """Simple Levenshtein distance fallback."""
        if len(s1) < len(s2):
            s1, s2 = s2, s1

        if len(s2) == 0:
            return 0.0

        previous_row = list(range(len(s2) + 1))
        for i, c1 in enumerate(s1):
            current_row = [i + 1]
            for j, c2 in enumerate(s2):
                insertions = previous_row[j + 1] + 1
                deletions = current_row[j] + 1
                substitutions = previous_row[j] + (c1 != c2)
                current_row.append(min(insertions, deletions, substitutions))
            previous_row = current_row

        max_len = max(len(s1), len(s2))
        return 1.0 - (previous_row[-1] / max_len)
