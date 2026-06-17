"""Amount and date normalizers."""

import logging
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_EVEN, InvalidOperation
from typing import Any, Optional

from recon.rules.dsl import FieldConversion, AmountNormalization, SignConvention

logger = logging.getLogger(__name__)


def parse_amount(value: Any, fc: FieldConversion) -> float:
    """Parse a raw amount value into a float, handling various formats."""
    if value is None:
        return 0.0

    if isinstance(value, (int, float)):
        result = float(value)
    else:
        s = str(value).strip()
        if not s or s == "-":
            return 0.0
        # Remove thousands separator
        if fc.thousands_separator:
            s = s.replace(fc.thousands_separator, "")
        # Normalize decimal separator
        if fc.decimal_separator and fc.decimal_separator != ".":
            s = s.replace(fc.decimal_separator, ".")
        # Remove currency symbols
        s = s.replace("$", "").replace("€", "").replace("£", "").replace("¥", "")
        try:
            result = float(s)
        except ValueError:
            # Try with comma as decimal (European format without thousands sep)
            if "," in s:
                s2 = s.replace(",", ".")
                result = float(s2)
            else:
                raise

    # Apply multiplier
    result *= fc.multiplier

    return result


def parse_date(value: Any, fc: FieldConversion) -> Optional[str]:
    """Parse a raw date value into ISO 8601 string."""
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")

    s = str(value).strip()
    if not s:
        return None

    format_str = fc.format
    if format_str:
        try:
            dt = datetime.strptime(s, format_str)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # Try common formats
    common_formats = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y%m%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
    ]
    for fmt in common_formats:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    logger.warning("Could not parse date: %r", s)
    return None


class AmountNormalizer:
    """Normalizes amounts: sign conventions, rounding."""

    @classmethod
    def normalize(
        cls,
        record: dict[str, Any],
        normalization: AmountNormalization,
        source_name: str,
    ) -> dict[str, Any]:
        """Apply amount normalization to a record."""
        result = dict(record)

        if "amount" not in result or result["amount"] is None:
            return result

        amount = float(result["amount"])

        # Apply sign convention
        sign_conv = normalization.sign_conventions.get(source_name)
        if sign_conv and sign_conv.type_column:
            tx_type = str(result.get(sign_conv.type_column, "")).upper()
            if tx_type in [v.upper() for v in sign_conv.debit_values]:
                # Debit: ensure positive
                amount = abs(amount)
            elif tx_type in [v.upper() for v in sign_conv.credit_values]:
                # Credit: ensure negative
                amount = -abs(amount)

        # Apply sign indicators
        if sign_conv and sign_conv.debit_indicator:
            raw = str(result.get("amount", ""))
            if sign_conv.debit_indicator in raw:
                amount = abs(amount)
        if sign_conv and sign_conv.credit_indicator:
            raw = str(result.get("amount", ""))
            if sign_conv.credit_indicator in raw:
                amount = -abs(amount)

        # Round
        try:
            d = Decimal(str(amount))
            rounded = d.quantize(
                Decimal(f"0.{'0' * normalization.decimal_places}"),
                rounding=ROUND_HALF_EVEN,
            )
            result["amount"] = float(rounded)
        except (InvalidOperation, ValueError):
            # Keep original if rounding fails
            result["amount"] = amount

        return result


class DateNormalizer:
    """Normalizes transaction dates to ISO 8601 format."""

    @classmethod
    def normalize(
        cls,
        record: dict[str, Any],
        date_formats: dict[str, list[str]],
        source_name: str,
    ) -> dict[str, Any]:
        """Parse and normalize the transaction_date field."""
        result = dict(record)

        if "transaction_date" not in result:
            return result

        raw = result["transaction_date"]
        if raw is None:
            return result

        # Already in ISO format?
        if isinstance(raw, str) and len(raw) == 10 and raw[4] == "-":
            return result
        if isinstance(raw, (datetime, date)):
            result["transaction_date"] = (
                raw.strftime("%Y-%m-%d") if isinstance(raw, datetime)
                else raw.strftime("%Y-%m-%d")
            )
            return result

        s = str(raw).strip()
        formats = date_formats.get(source_name, [])
        if not formats:
            formats = [
                "%Y-%m-%d", "%Y/%m/%d", "%Y%m%d",
                "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%m-%d-%Y",
            ]

        for fmt in formats:
            try:
                dt = datetime.strptime(s, fmt)
                result["transaction_date"] = dt.strftime("%Y-%m-%d")
                return result
            except ValueError:
                continue

        logger.warning("Could not normalize date '%s' for source '%s'", s, source_name)
        return result
