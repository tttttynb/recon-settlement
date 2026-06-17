"""Validation rule engine — apply predicate rules to records."""

import logging
from datetime import datetime, date
from typing import Any, Optional

from recon.rules.dsl import ValidationRule, ValidationConfig

logger = logging.getLogger(__name__)


class ValidationRunner:
    """Applies validation rules to normalized records."""

    @classmethod
    def validate_all(
        cls,
        records: list[dict[str, Any]],
        config: ValidationConfig,
    ) -> list[dict[str, Any]]:
        """
        Validate all records. Each record gets a '_validation_errors' key
        with a list of error dicts {rule, severity, message}.
        """
        for record in records:
            errors = []
            for rule in config.rules:
                error = cls._check_rule(record, rule)
                if error:
                    errors.append(error)
            record["_validation_errors"] = errors
            record["_is_valid"] = len(
                [e for e in errors if e["severity"] == "error"]
            ) == 0

        return records

    @classmethod
    def _check_rule(cls, record: dict, rule: ValidationRule) -> Optional[dict]:
        field = rule.field
        value = record.get(field)
        condition = rule.condition

        try:
            if condition == "not_empty":
                if value is None or (isinstance(value, str) and value.strip() == ""):
                    return {
                        "rule": rule.name,
                        "severity": rule.severity,
                        "message": f"'{field}' is empty",
                    }
                return None

            if condition == "in_list":
                if value not in rule.values:
                    return {
                        "rule": rule.name,
                        "severity": rule.severity,
                        "message": f"'{field}' value '{value}' not in {rule.values}",
                    }
                return None

            if condition == "between":
                if rule.min is not None and value < rule.min:
                    return {
                        "rule": rule.name,
                        "severity": rule.severity,
                        "message": f"'{field}' value {value} < {rule.min}",
                    }
                if rule.max is not None and value > rule.max:
                    return {
                        "rule": rule.name,
                        "severity": rule.severity,
                        "message": f"'{field}' value {value} > {rule.max}",
                    }
                return None

            # Comparison operators
            if condition in (">", ">=", "<", "<=", "==", "!="):
                threshold = rule.values[0] if rule.values else rule.min
                if threshold is None:
                    return None

                result = {
                    ">": lambda a, b: a > b,
                    ">=": lambda a, b: a >= b,
                    "<": lambda a, b: a < b,
                    "<=": lambda a, b: a <= b,
                    "==": lambda a, b: a == b,
                    "!=": lambda a, b: a != b,
                }[condition](value, threshold)

                if not result:
                    return {
                        "rule": rule.name,
                        "severity": rule.severity,
                        "message": f"'{field}' {value} {condition} {threshold} is False",
                    }
                return None

        except (TypeError, ValueError) as e:
            return {
                "rule": rule.name,
                "severity": rule.severity,
                "message": f"Validation error for '{field}': {e}",
            }

        return None
