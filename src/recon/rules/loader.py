"""YAML rule loader with schema validation."""

import logging
from pathlib import Path
from typing import Any, Optional

import yaml

from recon.rules.dsl import (
    RuleConfig,
    SourceDef,
    TypeConversions,
    FieldConversion,
    AmountNormalization,
    SignConvention,
    ValidationConfig,
    ValidationRule,
    MatchingConfig,
    BlockingConfig,
    BlockingKey,
    PassConfig,
    ExceptionConfig,
    SettlementConfig,
)

logger = logging.getLogger(__name__)


class RuleLoadError(Exception):
    """Raised when a rule file fails to load or validate."""
    pass


class YamlRuleLoader:
    """Loads and validates reconciliation rule files."""

    REQUIRED_TOP_KEYS = {"sources", "field_mappings"}

    @classmethod
    def load(cls, path: str) -> RuleConfig:
        """Load and validate a YAML rule file, returning a RuleConfig."""
        file_path = Path(path)
        if not file_path.exists():
            raise RuleLoadError(f"Config file not found: {path}")

        with open(file_path, "r", encoding="utf-8") as f:
            try:
                raw = yaml.safe_load(f)
            except yaml.YAMLError as e:
                raise RuleLoadError(f"YAML parse error: {e}")

        if raw is None:
            raise RuleLoadError(f"Config file is empty: {path}")

        return cls._parse(raw, path)

    @classmethod
    def _parse(cls, raw: dict, path: str) -> RuleConfig:
        errors = []

        # Check required keys
        missing = cls.REQUIRED_TOP_KEYS - set(raw.keys())
        if missing:
            errors.append(f"Missing required top-level keys: {missing}")

        config = RuleConfig()

        # Workflow metadata
        wf = raw.get("workflow", {})
        config.workflow_name = wf.get("name", Path(path).stem)
        config.description = wf.get("description", "")

        # Sources
        for src in raw.get("sources", []):
            try:
                config.sources.append(SourceDef(
                    name=src["name"],
                    type=src.get("type", "csv"),
                    file_pattern=src.get("file_pattern", "*"),
                    delimiter=src.get("delimiter", ","),
                    encoding=src.get("encoding", "utf-8-sig"),
                    header_row=src.get("header_row", 0),
                    skip_rows=src.get("skip_rows", []),
                    sheet_name=src.get("sheet_name"),
                ))
            except KeyError as e:
                errors.append(f"Source missing required field: {e}")

        # Field mappings
        config.field_mappings = raw.get("field_mappings", {})

        # Type conversions
        for field, tc_raw in raw.get("type_conversions", {}).items():
            tc = TypeConversions(
                target_type=tc_raw.get("target_type", "string"),
                precision=tc_raw.get("precision", 2),
            )
            for src_name, fc_raw in tc_raw.items():
                if src_name in ("target_type", "precision"):
                    continue
                tc.per_source[src_name] = FieldConversion(
                    source_type=fc_raw.get("source_type", "string"),
                    format=fc_raw.get("format"),
                    decimal_separator=fc_raw.get("decimal_separator", "."),
                    thousands_separator=fc_raw.get("thousands_separator", ""),
                    multiplier=fc_raw.get("multiplier", 1.0),
                    uppercase=fc_raw.get("uppercase", False),
                    strip=fc_raw.get("strip", False),
                    timezone=fc_raw.get("timezone", "UTC"),
                    enum_map=fc_raw.get("enum_map", {}),
                )
            config.type_conversions[field] = tc

        # Amount normalization
        an_raw = raw.get("amount_normalization", {})
        sign_convs = {}
        for src_name, sc_raw in an_raw.get("sign_conventions", {}).items():
            sign_convs[src_name] = SignConvention(
                debit_indicator=sc_raw.get("debit_indicator", ""),
                credit_indicator=sc_raw.get("credit_indicator", ""),
                type_column=sc_raw.get("type_column"),
                debit_values=sc_raw.get("debit_values", []),
                credit_values=sc_raw.get("credit_values", []),
                sign_convention=sc_raw.get("sign_convention", "natural"),
            )
        config.amount_normalization = AmountNormalization(
            sign_conventions=sign_convs,
            decimal_places=an_raw.get("rounding", {}).get("decimal_places", 2)
                if isinstance(an_raw.get("rounding"), dict) else 2,
            rounding_mode=an_raw.get("rounding", {}).get("rounding_mode", "half_even")
                if isinstance(an_raw.get("rounding"), dict) else "half_even",
        )

        # Date formats
        config.date_formats = raw.get("date_formats", {})

        # Validation rules
        val_raw = raw.get("validation", {})
        rules = []
        for r in val_raw.get("rules", []):
            rules.append(ValidationRule(
                name=r.get("name", ""),
                description=r.get("description", ""),
                field=r.get("field", ""),
                condition=r.get("condition", ""),
                values=r.get("values", []),
                min=r.get("min"),
                max=r.get("max"),
                severity=r.get("severity", "error"),
            ))
        config.validation = ValidationConfig(
            rules=rules,
            on_failure=val_raw.get("on_failure", "record_exception"),
        )

        # Matching config
        match_raw = raw.get("matching", {})
        blocking_raw = match_raw.get("blocking", {})
        blocking_keys = []
        for bk in blocking_raw.get("keys", []):
            blocking_keys.append(BlockingKey(
                name=bk.get("name", ""),
                type=bk.get("type", "amount_bucket"),
                bucket_size=bk.get("bucket_size", 10.0),
                field=bk.get("field", ""),
                chars=bk.get("chars", 3),
            ))
        config.matching = MatchingConfig(
            blocking=BlockingConfig(
                enabled=blocking_raw.get("enabled", True),
                keys=blocking_keys,
            ),
            passes=[
                PassConfig(
                    name=p.get("name", ""),
                    strategy=p.get("strategy", "exact"),
                    description=p.get("description", ""),
                    match_fields=p.get("match_fields", []),
                    confidence=p.get("confidence", 1.0),
                    auto_confirm=p.get("auto_confirm", True),
                    min_confidence=p.get("min_confidence", 0.85),
                    dimensions=p.get("dimensions", {}),
                )
                for p in match_raw.get("passes", [])
            ],
        )

        # Exceptions
        exc_raw = raw.get("exceptions", {})
        config.exceptions = ExceptionConfig(
            auto_escalate_after_days=exc_raw.get("auto_escalate_after_days", 7),
        )

        # Settlement
        set_raw = raw.get("settlement", {})
        config.settlement = SettlementConfig(
            currency=set_raw.get("currency", "USD"),
            netting=set_raw.get("netting", True),
            report_format=set_raw.get("report_format", "xlsx"),
        )

        if errors:
            raise RuleLoadError("; ".join(errors))

        logger.info("Loaded rule config: %s (%d sources, %d match passes)",
                     config.workflow_name, len(config.sources), len(config.matching.passes))
        return config
