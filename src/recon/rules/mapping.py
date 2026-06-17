"""Field mapper — rename source column names to canonical field names."""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class FieldMapper:
    """Maps source-specific column names to canonical field names."""

    CANONICAL_FIELDS = [
        "transaction_id",
        "reference_number",
        "transaction_date",
        "amount",
        "currency",
        "entity_name",
        "description",
    ]

    @classmethod
    def apply(
        cls,
        record: dict[str, Any],
        source_name: str,
        field_mappings: dict[str, dict[str, str]],
    ) -> dict[str, Any]:
        """
        Apply field mapping to a single record.

        Args:
            record: Raw record dict.
            source_name: Source name (e.g., 'bank', 'ledger').
            field_mappings: Full field mappings dict.

        Returns:
            Dict with canonical field names.
        """
        mappings = field_mappings.get(source_name, {})
        if not mappings:
            # No mappings defined — try to use record as-is
            return dict(record)

        mapped = {}
        extra = {}

        for original_key, value in record.items():
            canonical = mappings.get(original_key)
            if canonical:
                mapped[canonical] = value
            else:
                extra[original_key] = value

        # Store extra fields under a metadata key
        if extra:
            mapped["_extra_fields"] = extra

        return mapped

    @classmethod
    def reverse_map(
        cls,
        mapped_record: dict[str, Any],
        source_name: str,
        field_mappings: dict[str, dict[str, str]],
    ) -> dict[str, Any]:
        """Reverse mapping — canonical back to source column names."""
        mappings = field_mappings.get(source_name, {})
        reverse = {v: k for k, v in mappings.items()}
        result = {}
        for canonical, value in mapped_record.items():
            if canonical == "_extra_fields":
                result.update(value)
            elif canonical in reverse:
                result[reverse[canonical]] = value
            else:
                result[canonical] = value
        return result
