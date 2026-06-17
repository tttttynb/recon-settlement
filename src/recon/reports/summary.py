"""Reconciliation summary report generator."""

import logging
from typing import Any, Optional

from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class SummaryReporter:
    """Generates reconciliation summary reports."""

    def __init__(self, uow: UnitOfWork):
        self.uow = uow

    def generate(self, workflow_id: int) -> dict[str, Any]:
        """Generate a comprehensive reconciliation summary."""
        wf = self.uow.workflows.get(workflow_id)
        if wf is None:
            return {"error": f"Workflow #{workflow_id} not found"}

        # Get all transactions grouped by source
        transactions = self.uow.transactions.get_by_workflow(workflow_id)
        sources: dict[str, list] = {}
        for tx in transactions:
            if tx.source not in sources:
                sources[tx.source] = []
            sources[tx.source].append(tx)

        # Get matches by pass
        matches = self.uow.matches.get_by_workflow(workflow_id)
        matches_by_pass: dict[str, list] = {}
        for m in matches:
            if m.match_pass not in matches_by_pass:
                matches_by_pass[m.match_pass] = []
            matches_by_pass[m.match_pass].append(m)

        # Get exceptions by type
        exceptions = self.uow.exceptions.get_by_workflow(workflow_id)
        exceptions_by_type: dict[str, list] = {}
        for exc in exceptions:
            if exc.exception_type not in exceptions_by_type:
                exceptions_by_type[exc.exception_type] = []
            exceptions_by_type[exc.exception_type].append(exc)

        # Get settlement
        settlement = self.uow.settlements.get_by_workflow(workflow_id)

        # Build report
        source_summaries = {}
        for source_name, txs in sources.items():
            valid = [t for t in txs if t.is_valid]
            invalid = [t for t in txs if not t.is_valid]
            total_amount = sum(t.amount for t in txs if t.amount is not None)
            source_summaries[source_name] = {
                "total_count": len(txs),
                "valid_count": len(valid),
                "invalid_count": len(invalid),
                "total_amount": round(total_amount, 2),
            }

        match_summary = {
            pass_name: len(mlist)
            for pass_name, mlist in matches_by_pass.items()
        }

        exception_summary = {
            exc_type: len(elist)
            for exc_type, elist in exceptions_by_type.items()
        }

        return {
            "workflow_id": workflow_id,
            "workflow_name": wf.name,
            "status": wf.status,
            "sources": source_summaries,
            "matches": {
                "total": len(matches),
                "by_pass": match_summary,
            },
            "exceptions": {
                "total": len(exceptions),
                "by_type": exception_summary,
            },
            "settlement": {
                "net_amount": settlement.net_settlement_amount if settlement else None,
                "direction": settlement.net_settlement_direction if settlement else None,
                "status": settlement.status if settlement else "pending",
            },
        }
