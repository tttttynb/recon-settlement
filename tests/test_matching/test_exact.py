"""Tests for exact matching."""

from recon.matching.exact import ExactMatcher
from recon.rules.dsl import PassConfig


class TestExactMatcher:
    def test_exact_match_by_transaction_id(self):
        matcher = ExactMatcher()
        config = PassConfig(
            name="exact",
            strategy="exact",
            match_fields=["transaction_id"],
        )

        a = [
            {"id": 1, "transaction_id": "TX001", "amount": 100.0},
            {"id": 2, "transaction_id": "TX002", "amount": 200.0},
        ]
        b = [
            {"id": 10, "transaction_id": "TX001", "amount": 100.0},
            {"id": 11, "transaction_id": "TX999", "amount": 999.0},
        ]

        matches = matcher.match(a, b, config)

        assert len(matches) == 1
        assert matches[0].transaction_a_id == 1
        assert matches[0].transaction_b_id == 10
        assert matches[0].confidence == 1.0

    def test_exact_match_fallback_fields(self):
        matcher = ExactMatcher()
        config = PassConfig(
            name="exact",
            strategy="exact",
            match_fields=["transaction_id", "reference_number"],
        )

        a = [
            {"id": 1, "transaction_id": None, "reference_number": "REF-100", "amount": 100.0},
        ]
        b = [
            {"id": 10, "transaction_id": None, "reference_number": "REF-100", "amount": 100.0},
        ]

        matches = matcher.match(a, b, config)

        assert len(matches) == 1
        assert matches[0].transaction_a_id == 1

    def test_no_match(self):
        matcher = ExactMatcher()
        config = PassConfig(
            name="exact",
            strategy="exact",
            match_fields=["transaction_id"],
        )

        a = [{"id": 1, "transaction_id": "TX001"}]
        b = [{"id": 10, "transaction_id": "TX999"}]

        matches = matcher.match(a, b, config)

        assert len(matches) == 0

    def test_duplicate_handling(self):
        """First matched B should not be matched again."""
        matcher = ExactMatcher()
        config = PassConfig(
            name="exact",
            strategy="exact",
            match_fields=["transaction_id"],
        )

        a = [
            {"id": 1, "transaction_id": "TX001"},
            {"id": 2, "transaction_id": "TX001"},  # Duplicate A
        ]
        b = [
            {"id": 10, "transaction_id": "TX001"},
        ]

        matches = matcher.match(a, b, config)

        assert len(matches) == 1  # Only first A matched
