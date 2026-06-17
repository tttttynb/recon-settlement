"""Normalize stage — apply rule engine to imported transactions."""

import json
import logging
from typing import Any

from recon.engine.types import StageContext
from recon.stages.base import BaseStage
from recon.rules.engine import RuleEngine, RuleConfig
from recon.rules.loader import YamlRuleLoader
from recon.storage.models import Transaction
from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class NormalizeStage(BaseStage):
    """
    Stage: Apply rule engine to normalize raw transactions.

    Config expects:
    {
        "source_name": "bank",     # Which source to normalize
        "rules_path": null,        # Path to YAML rules (optional, uses config from stage context)
        "rule_config": {...}       # Inline rule config dict (alternative to rules_path)
    }
    """

    def __init__(self, uow: UnitOfWork):
        super().__init__()
        self.uow = uow

    def execute(self, context: StageContext) -> dict[str, Any]:
        config = context.config
        source_name = config.get("source_name", "")

        # Load rule config
        rules_path = config.get("rules_path")
        rule_config_dict = config.get("rule_config")

        if rules_path:
            rule_config = YamlRuleLoader.load(rules_path)
        elif rule_config_dict:
            rule_config = YamlRuleLoader._parse(rule_config_dict, "<inline>")
        else:
            raise ValueError("Either 'rules_path' or 'rule_config' is required")

        # Fetch raw transactions for this source
        raw_transactions = self.uow.transactions.get_by_workflow(
            context.workflow_id, source=source_name
        )

        if not raw_transactions:
            logger.warning("No transactions found for source '%s'", source_name)
            return {"records_processed": 0, "source_name": source_name}

        # Convert ORM objects to dict records for rule engine
        records = []
        for tx in raw_transactions:
            record = {}
            if tx.raw_data:
                try:
                    record = json.loads(tx.raw_data)
                except json.JSONDecodeError:
                    record = {"_raw": tx.raw_data}
            record["_tx_id"] = tx.id  # Track DB id
            records.append(record)

        # Run rule engine
        engine = RuleEngine(rule_config)
        normalized = engine.process(records, source_name)

        # Update transactions with normalized data
        for i, norm_record in enumerate(normalized):
            if i < len(raw_transactions):
                tx = raw_transactions[i]
                tx.transaction_id = norm_record.get("transaction_id")
                tx.reference_number = norm_record.get("reference_number")
                tx.transaction_date = norm_record.get("transaction_date")
                tx.amount = norm_record.get("amount")
                tx.currency = norm_record.get("currency", "USD")
                tx.entity_name = norm_record.get("entity_name")
                tx.description = norm_record.get("description")
                tx.normalized_data = json.dumps(norm_record, default=str)
                tx.is_valid = 1 if norm_record.get("_is_valid", True) else 0
                tx.validation_errors = json.dumps(
                    norm_record.get("_validation_errors", [])
                )

        self.uow.commit()

        valid_count = sum(1 for r in normalized if r.get("_is_valid", True))
        logger.info(
            "Normalized %d records for '%s' (%d valid, %d with errors)",
            len(normalized), source_name, valid_count, len(normalized) - valid_count,
        )

        return {
            "records_processed": len(normalized),
            "valid_count": valid_count,
            "error_count": len(normalized) - valid_count,
            "source_name": source_name,
        }
