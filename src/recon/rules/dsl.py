"""DSL type definitions for rule configuration schema validation."""

from dataclasses import dataclass, field as dc_field
from typing import Any, Optional


@dataclass
class SourceDef:
    name: str
    type: str  # csv, xlsx, json
    file_pattern: str = "*"
    delimiter: str = ","
    encoding: str = "utf-8-sig"
    header_row: int = 0
    skip_rows: list[int] = dc_field(default_factory=list)
    sheet_name: Optional[str] = None


@dataclass
class FieldConversion:
    source_type: str = "string"
    format: Optional[str] = None
    decimal_separator: str = "."
    thousands_separator: str = ""
    multiplier: float = 1.0
    uppercase: bool = False
    strip: bool = False
    timezone: str = "UTC"
    enum_map: dict[str, str] = dc_field(default_factory=dict)


@dataclass
class TypeConversions:
    target_type: str = "string"
    precision: int = 2
    per_source: dict[str, FieldConversion] = dc_field(default_factory=dict)


@dataclass
class SignConvention:
    debit_indicator: str = ""
    credit_indicator: str = ""
    type_column: Optional[str] = None
    debit_values: list[str] = dc_field(default_factory=list)
    credit_values: list[str] = dc_field(default_factory=list)
    sign_convention: str = "natural"


@dataclass
class AmountNormalization:
    sign_conventions: dict[str, SignConvention] = dc_field(default_factory=dict)
    decimal_places: int = 2
    rounding_mode: str = "half_even"


@dataclass
class ValidationRule:
    name: str = ""
    description: str = ""
    field: str = ""
    condition: str = ""   # >, <, >=, <=, ==, !=, in_list, not_empty, between
    values: list[Any] = dc_field(default_factory=list)
    min: Optional[Any] = None
    max: Optional[Any] = None
    severity: str = "error"  # error | warning


@dataclass
class ValidationConfig:
    rules: list[ValidationRule] = dc_field(default_factory=list)
    on_failure: str = "record_exception"  # record_exception | skip_record | halt


@dataclass
class MatchDimension:
    tolerance: float = 0.01
    weight: float = 1.0
    field: str = ""


@dataclass
class DateDimension(MatchDimension):
    tolerance_days: int = 2


@dataclass
class NameDimension(MatchDimension):
    algorithm: str = "jaro_winkler"
    threshold: float = 0.90


@dataclass
class FuzzyMatchConfig:
    min_confidence: float = 0.85
    auto_confirm: bool = False
    dimensions: dict[str, Any] = dc_field(default_factory=dict)


@dataclass
class PassConfig:
    name: str = ""
    strategy: str = "exact"  # exact | fuzzy
    description: str = ""
    match_fields: list[str] = dc_field(default_factory=list)
    confidence: float = 1.0
    auto_confirm: bool = True
    min_confidence: float = 0.85
    dimensions: dict[str, Any] = dc_field(default_factory=dict)


@dataclass
class BlockingKey:
    name: str = ""
    type: str = "amount_bucket"  # amount_bucket | prefix
    bucket_size: float = 10.0
    field: str = ""
    chars: int = 3


@dataclass
class BlockingConfig:
    enabled: bool = True
    keys: list[BlockingKey] = dc_field(default_factory=list)


@dataclass
class MatchingConfig:
    blocking: BlockingConfig = dc_field(default_factory=BlockingConfig)
    passes: list[PassConfig] = dc_field(default_factory=list)


@dataclass
class ExceptionConfig:
    auto_escalate_after_days: int = 7


@dataclass
class SettlementConfig:
    currency: str = "USD"
    netting: bool = True
    report_format: str = "xlsx"


@dataclass
class RuleConfig:
    """Complete rule configuration parsed from YAML."""
    workflow_name: str = ""
    description: str = ""
    sources: list[SourceDef] = dc_field(default_factory=list)
    field_mappings: dict[str, dict[str, str]] = dc_field(default_factory=dict)
    type_conversions: dict[str, TypeConversions] = dc_field(default_factory=dict)
    amount_normalization: AmountNormalization = dc_field(default_factory=AmountNormalization)
    date_formats: dict[str, list[str]] = dc_field(default_factory=dict)
    validation: ValidationConfig = dc_field(default_factory=ValidationConfig)
    matching: MatchingConfig = dc_field(default_factory=MatchingConfig)
    exceptions: ExceptionConfig = dc_field(default_factory=ExceptionConfig)
    settlement: SettlementConfig = dc_field(default_factory=SettlementConfig)
