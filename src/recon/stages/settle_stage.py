"""Settle stage — calculate settlement and generate final report."""

import logging
from typing import Any

from recon.engine.types import StageContext
from recon.stages.base import BaseStage
from recon.settlement.calculator import SettlementCalculator
from recon.settlement.reporter import SettlementReporter
from recon.exception.tracker import ExceptionTracker
from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class SettleStage(BaseStage):
    """
    Stage: Calculate settlement, record exceptions, generate reports.

    Config expects:
    {
        "source_a": "bank",
        "source_b": "ledger",
        "currency": "USD"
    }
    """

    def __init__(self, uow: UnitOfWork):
        super().__init__()
        self.uow = uow

    def execute(self, context: StageContext) -> dict[str, Any]:
        config = context.config
        source_a = config.get("source_a", "")
        source_b = config.get("source_b", "")
        currency = config.get("currency", "USD")

        # Calculate settlement
        calculator = SettlementCalculator(self.uow)
        settlement_data = calculator.calculate(
            context.workflow_id, source_a, source_b, currency
        )

        # Build and persist settlement report
        reporter = SettlementReporter(self.uow)
        settlement = reporter.build_report(context.workflow_id, settlement_data)

        # Track unmatched as exceptions
        unmatched_a = self.uow.transactions.get_by_workflow(
            context.workflow_id, source=source_a
        )
        # Find unmatched A (those not in any match)
        matches = self.uow.matches.get_by_workflow(context.workflow_id)
        matched_a_ids = {m.transaction_a_id for m in matches}
        matched_b_ids = {m.transaction_b_id for m in matches}

        tracker = ExceptionTracker(self.uow)

        # Record unmatched A
        unmatched_a_list = [tx for tx in unmatched_a if tx.id not in matched_a_ids and tx.is_valid]
        if unmatched_a_list:
            tracker.record_unmatched(
                context.workflow_id,
                [self._tx_to_dict(tx) for tx in unmatched_a_list],
                source_a,
            )

        # Record unmatched B
        unmatched_b = self.uow.transactions.get_by_workflow(
            context.workflow_id, source=source_b
        )
        unmatched_b_list = [tx for tx in unmatched_b if tx.id not in matched_b_ids and tx.is_valid]
        if unmatched_b_list:
            tracker.record_unmatched(
                context.workflow_id,
                [self._tx_to_dict(tx) for tx in unmatched_b_list],
                source_b,
            )

        # Record validation errors as exceptions
        all_txs = self.uow.transactions.get_by_workflow(context.workflow_id)
        invalid_txs = [self._tx_to_dict(tx) for tx in all_txs if not tx.is_valid]
        if invalid_txs:
            tracker.record_validation_errors(context.workflow_id, invalid_txs)

        self.uow.commit()

        logger.info(
            "Settlement complete: %s | net=%s %s",
            settlement.net_settlement_direction,
            settlement.net_settlement_amount,
            settlement.currency,
        )

        return {
            "net_settlement_amount": settlement.net_settlement_amount,
            "net_settlement_direction": settlement.net_settlement_direction,
            "matched_count": settlement.matched_count,
            "exception_count": len(unmatched_a_list) + len(unmatched_b_list),
        }

    def _tx_to_dict(self, tx) -> dict[str, Any]:
        return {
            "id": tx.id,
            "transaction_id": tx.transaction_id,
            "reference_number": tx.reference_number,
            "transaction_date": tx.transaction_date,
            "amount": tx.amount,
            "currency": tx.currency,
            "entity_name": tx.entity_name,
            "description": tx.description,
            "_source_name": tx.source,
            "_is_valid": tx.is_valid,
            "_validation_errors": tx.validation_errors,
        }
