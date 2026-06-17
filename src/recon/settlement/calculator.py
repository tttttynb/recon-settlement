"""Net settlement calculator."""

import logging
from typing import Any

from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class SettlementCalculator:
    """Calculates net settlement amounts between two sources."""

    def __init__(self, uow: UnitOfWork):
        self.uow = uow

    def calculate(
        self,
        workflow_id: int,
        source_a: str,
        source_b: str,
        currency: str = "USD",
    ) -> dict[str, Any]:
        """
        Calculate settlement summary between two sources.

        Returns a dict with:
        - source_a total count & amount
        - source_b total count & amount
        - matched count & amount
        - exception count & amount
        - net settlement amount & direction
        """
        # Source totals
        a_count = self.uow.transactions.get_count_by_source(workflow_id, source_a)
        b_count = self.uow.transactions.get_count_by_source(workflow_id, source_b)
        a_total = self.uow.transactions.get_total_amount_by_source(workflow_id, source_a)
        b_total = self.uow.transactions.get_total_amount_by_source(workflow_id, source_b)

        # Matched
        matches = self.uow.matches.get_by_workflow(workflow_id)
        matched_count = len(matches)
        # Sum of A-side matched amounts
        matched_a_ids = [m.transaction_a_id for m in matches]
        matched_amount = 0.0
        if matched_a_ids:
            txs = self.uow.transactions.get_by_ids(matched_a_ids)
            matched_amount = sum(tx.amount for tx in txs if tx.amount is not None)

        # Exceptions
        exceptions = self.uow.exceptions.get_by_workflow(workflow_id)
        exception_count = len(exceptions)
        exception_amount = 0.0

        # Net settlement: difference between source totals of matched items
        # Positive -> source_a has more (owes source_b)
        adjusted_a = a_total
        adjusted_b = b_total

        if a_count > 0 and b_count > 0:
            # Net amount: compare source totals
            net_amount = round(a_total - b_total, 2)
        else:
            net_amount = 0.0

        if net_amount > 0.01:
            direction = f"{source_a}_to_{source_b}"
        elif net_amount < -0.01:
            direction = f"{source_b}_to_{source_a}"
            net_amount = abs(net_amount)
        else:
            direction = "balanced"
            net_amount = 0.0

        result = {
            "source_a": source_a,
            "source_b": source_b,
            "currency": currency,
            "source_a_count": a_count,
            "source_b_count": b_count,
            "source_a_total": round(a_total, 2),
            "source_b_total": round(b_total, 2),
            "matched_count": matched_count,
            "matched_amount": round(matched_amount, 2),
            "exception_count": exception_count,
            "exception_amount": round(exception_amount, 2),
            "net_settlement_amount": round(net_amount, 2),
            "net_settlement_direction": direction,
        }

        logger.info(
            "Settlement: %s vs %s — net=%s %s (direction=%s)",
            source_a, source_b, net_amount, currency, direction,
        )
        return result
