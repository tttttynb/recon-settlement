"""RuleEngine — orchestrates all rule processing stages for a batch of records."""

import logging
from typing import Any

from recon.rules.dsl import RuleConfig
from recon.rules.mapping import FieldMapper
from recon.rules.convert import TypeConverter
from recon.rules.normalize import AmountNormalizer, DateNormalizer
from recon.rules.validate import ValidationRunner

logger = logging.getLogger(__name__)

# Re-export for convenience
__all__ = ["RuleEngine", "RuleConfig"]


class RuleEngine:
    """
    Applies the full rule pipeline to raw records from a source:
      1. Field mapping (rename columns)
      2. Type conversion (parse amounts, dates, enums)
      3. Amount normalization (sign conventions, rounding)
      4. Date normalization (parse to ISO 8601)
      5. Validation (predicate rules)
    """

    def __init__(self, config: RuleConfig):
        self.config = config

    def process(
        self,
        records: list[dict[str, Any]],
        source_name: str,
    ) -> list[dict[str, Any]]:
        """
        Run all rule stages on a batch of records.

        Args:
            records: Raw parsed records.
            source_name: Which source these records came from.

        Returns:
            Normalized and validated records.
        """
        normalized_records = []

        for i, record in enumerate(records):
            try:
                # Step 1: Field mapping
                mapped = FieldMapper.apply(
                    record, source_name, self.config.field_mappings
                )

                # Step 2: Type conversion
                converted = TypeConverter.convert(
                    mapped, source_name, self.config.type_conversions
                )

                # Step 3: Amount normalization
                normalized = AmountNormalizer.normalize(
                    converted, self.config.amount_normalization, source_name
                )

                # Step 4: Date normalization
                normalized = DateNormalizer.normalize(
                    normalized, self.config.date_formats, source_name
                )

                # Store row index for traceability
                normalized["_source_row"] = i
                normalized["_source_name"] = source_name

                normalized_records.append(normalized)

            except Exception as e:
                logger.error(
                    "Rule processing failed for record %d from '%s': %s",
                    i, source_name, e,
                )
                # Create error record
                normalized_records.append({
                    "_source_row": i,
                    "_source_name": source_name,
                    "_processing_error": str(e),
                    "_is_valid": False,
                    "_validation_errors": [{
                        "rule": "processing_error",
                        "severity": "error",
                        "message": str(e),
                    }],
                })

        # Step 5: Validation
        if self.config.validation.rules:
            normalized_records = ValidationRunner.validate_all(
                normalized_records, self.config.validation
            )

        logger.info(
            "Rule engine processed %d records from '%s'",
            len(normalized_records), source_name,
        )
        return normalized_records
