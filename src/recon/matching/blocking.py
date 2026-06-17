"""Blocking key generator — reduces fuzzy matching search space."""

import logging
from datetime import datetime, date
from typing import Any

from recon.rules.dsl import BlockingKey, BlockingConfig

logger = logging.getLogger(__name__)


class BlockingKeyGenerator:
    """
    Generates blocking keys to partition the fuzzy matching search space.

    Instead of comparing every A × B pair (O(N×M)), we only compare
    pairs that share the same blocking key. For reconciliation data,
    this reduces comparisons by 100-500x.
    """

    @classmethod
    def generate(
        cls,
        transaction: dict[str, Any],
        keys: list[BlockingKey],
        separator: str = ":",
    ) -> str:
        """
        Generate a composite blocking key for a transaction.

        Example: "amount_120:name_ACM:date_202606"
        """
        parts = []
        for key_def in keys:
            part = cls._generate_single(transaction, key_def)
            if part:
                parts.append(part)

        return separator.join(parts) if parts else "default"

    @classmethod
    def _generate_single(cls, tx: dict[str, Any], key_def: BlockingKey) -> str:
        if key_def.type == "amount_bucket":
            amount = tx.get("amount")
            if amount is None:
                return ""
            bucket_size = key_def.bucket_size or 10.0
            bucket = round(float(amount) / bucket_size) * bucket_size
            return f"amt_{bucket:.2f}"

        elif key_def.type == "prefix":
            field = key_def.field or "entity_name"
            value = str(tx.get(field) or "")
            chars = key_def.chars or 3
            if value:
                prefix = value.strip().upper()[:chars]
                return f"pre_{prefix}"

        elif key_def.type == "date_month":
            date_val = tx.get("transaction_date")
            if date_val is None:
                return ""
            dt = cls._to_date(date_val)
            if dt:
                return f"mon_{dt.year}{dt.month:02d}"

        return ""

    @staticmethod
    def _to_date(value: Any) -> date | None:
        if isinstance(value, date):
            return value
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, str):
            for fmt in ["%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%d/%m/%Y"]:
                try:
                    return datetime.strptime(value.strip(), fmt).date()
                except ValueError:
                    continue
        return None

    @classmethod
    def build_index(
        cls,
        transactions: list[dict[str, Any]],
        keys: list[BlockingKey],
    ) -> dict[str, list[dict[str, Any]]]:
        """Build a blocking index: key -> list of transactions."""
        index: dict[str, list[dict]] = {}
        for tx in transactions:
            key = cls.generate(tx, keys)
            if key not in index:
                index[key] = []
            index[key].append(tx)
        logger.debug("Blocking index: %d blocks for %d transactions",
                     len(index), len(transactions))
        return index
