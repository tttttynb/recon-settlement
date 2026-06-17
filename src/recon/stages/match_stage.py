"""Match stage — run multi-pass reconciliation matching."""

import json
import logging
from typing import Any

from recon.engine.types import StageContext
from recon.stages.base import BaseStage
from recon.matching.multipass import MultiPassOrchestrator
from recon.rules.loader import YamlRuleLoader
from recon.storage.models import Transaction, Match
from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class MatchStage(BaseStage):
    """
    Stage: Run multi-pass matching between two sources.

    Config expects:
    {
        "source_a": "bank",
        "source_b": "ledger",
        "rules_path": "/path/to/rules.yaml",   # Or rule_config inline
        "rule_config": {...}
    }
    """

    def __init__(self, uow: UnitOfWork):
        super().__init__()
        self.uow = uow

    def execute(self, context: StageContext) -> dict[str, Any]:
        config = context.config
        source_a = config.get("source_a", "")
        source_b = config.get("source_b", "")

        # Load matching config
        rules_path = config.get("rules_path")
        rule_config_dict = config.get("rule_config")

        if rules_path:
            rule_config = YamlRuleLoader.load(rules_path)
        elif rule_config_dict:
            rule_config = YamlRuleLoader._parse(rule_config_dict, "<inline>")
        else:
            raise ValueError("Either 'rules_path' or 'rule_config' is required")

        # Fetch transactions from both sources
        txs_a = self.uow.transactions.get_by_workflow(
            context.workflow_id, source=source_a
        )
        txs_b = self.uow.transactions.get_by_workflow(
            context.workflow_id, source=source_b
        )

        # Convert to dicts with DB id
        records_a = [self._tx_to_dict(tx) for tx in txs_a if tx.is_valid]
        records_b = [self._tx_to_dict(tx) for tx in txs_b if tx.is_valid]

        logger.info(
            "Match stage: %d valid A (%s) × %d valid B (%s)",
            len(records_a), source_a, len(records_b), source_b,
        )

        # Run multi-pass matching
        orchestrator = MultiPassOrchestrator(rule_config.matching)
        matches, unmatched_a, unmatched_b = orchestrator.execute(records_a, records_b)

        # Persist matches
        match_count = 0
        for m in matches:
            match = Match(
                workflow_id=context.workflow_id,
                transaction_a_id=m.transaction_a_id,
                transaction_b_id=m.transaction_b_id,
                match_pass=m.match_pass,
                confidence_score=m.confidence,
                score_components=json.dumps(m.score_components, default=str),
                status="confirmed" if m.confidence >= 0.85 else "pending",
            )
            self.uow.matches.insert(match)
            match_count += 1

        self.uow.commit()

        return {
            "total_matches": match_count,
            "source_a": source_a,
            "source_b": source_b,
            "unmatched_a_count": len(unmatched_a),
            "unmatched_b_count": len(unmatched_b),
            "matches_by_pass": self._count_by_pass(matches),
        }

    def _tx_to_dict(self, tx: Transaction) -> dict[str, Any]:
        """Convert Transaction ORM to dict for matching."""
        return {
            "id": tx.id,
            "transaction_id": tx.transaction_id,
            "reference_number": tx.reference_number,
            "transaction_date": tx.transaction_date,
            "amount": tx.amount,
            "currency": tx.currency,
            "entity_name": tx.entity_name,
            "description": tx.description,
        }

    def _count_by_pass(self, matches: list) -> dict[str, int]:
        counts: dict[str, int] = {}
        for m in matches:
            counts[m.match_pass] = counts.get(m.match_pass, 0) + 1
        return counts
