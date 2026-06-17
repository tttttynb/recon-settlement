"""Type converter — convert string values to typed canonical formats."""

import logging
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any, Optional

from recon.rules.dsl import TypeConversions, FieldConversion
from recon.rules.normalize import parse_amount, parse_date

logger = logging.getLogger(__name__)


class TypeConverter:
    """Converts raw field values to typed formats based on conversion rules."""

    @classmethod
    def convert(
        cls,
        record: dict[str, Any],
        source_name: str,
        type_conversions: dict[str, TypeConversions],
    ) -> dict[str, Any]:
        """
        Apply type conversions to mapped record fields.

        Args:
            record: Mapped record with canonical field names.
            source_name: Source name.
            type_conversions: Type conversion rules per field.
        """
        converted = dict(record)

        for field_name, tc in type_conversions.items():
            if field_name not in converted:
                continue

            raw_value = converted[field_name]
            fc = tc.per_source.get(source_name)
            if fc is None:
                continue

            try:
                if tc.target_type == "decimal":
                    converted[field_name] = parse_amount(raw_value, fc)
                elif tc.target_type == "date":
                    converted[field_name] = parse_date(raw_value, fc)
                elif tc.target_type == "string":
                    converted[field_name] = cls._convert_string(raw_value, fc)
                elif tc.target_type == "integer":
                    converted[field_name] = cls._convert_integer(raw_value, fc)
                elif tc.target_type == "float":
                    converted[field_name] = cls._convert_float(raw_value, fc)
                # else: leave as-is
            except (ValueError, TypeError) as e:
                logger.warning(
                    "Type conversion failed for '%s.%s' (source '%s'): %s — value: %r",
                    field_name, tc.target_type, source_name, e, raw_value,
                )
                converted[f"_conv_error_{field_name}"] = str(e)

        return converted

    @staticmethod
    def _convert_string(value: Any, fc: FieldConversion) -> str:
        s = str(value) if value is not None else ""
        if fc.strip:
            s = s.strip()
        if fc.uppercase:
            s = s.upper()
        if fc.enum_map and s in fc.enum_map:
            s = fc.enum_map[s]
        return s

    @staticmethod
    def _convert_integer(value: Any, fc: FieldConversion) -> int:
        if isinstance(value, (int, float)):
            return int(value)
        s = str(value).strip()
        if fc.thousands_separator:
            s = s.replace(fc.thousands_separator, "")
        return int(float(s))

    @staticmethod
    def _convert_float(value: Any, fc: FieldConversion) -> float:
        if isinstance(value, (int, float)):
            return float(value)
        s = str(value).strip()
        if fc.thousands_separator:
            s = s.replace(fc.thousands_separator, "")
        if fc.decimal_separator != ".":
            s = s.replace(fc.decimal_separator, ".")
        return float(s)
