"""Settlement report builder."""

import json
import logging
from typing import Any, Optional

from recon.storage.models import Settlement
from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class SettlementReporter:
    """Builds and persists settlement reports."""

    def __init__(self, uow: UnitOfWork):
        self.uow = uow

    def build_report(
        self,
        workflow_id: int,
        settlement_data: dict[str, Any],
    ) -> Settlement:
        """Build and persist a settlement record."""
        direction = settlement_data.get("net_settlement_direction", "balanced")

        settlement = Settlement(
            workflow_id=workflow_id,
            source_a=settlement_data["source_a"],
            source_b=settlement_data["source_b"],
            currency=settlement_data.get("currency", "USD"),
            source_a_count=settlement_data["source_a_count"],
            source_b_count=settlement_data["source_b_count"],
            source_a_total=settlement_data["source_a_total"],
            source_b_total=settlement_data["source_b_total"],
            matched_count=settlement_data["matched_count"],
            matched_amount=settlement_data["matched_amount"],
            exception_count=settlement_data["exception_count"],
            exception_amount=settlement_data["exception_amount"],
            net_settlement_amount=settlement_data["net_settlement_amount"],
            net_settlement_direction=direction,
            report_data=json.dumps(settlement_data),
        )
        self.uow.settlements.insert(settlement)
        return settlement

    def get_settlement_display(self, data: dict[str, Any]) -> str:
        """Format settlement data for display."""
        lines = [
            "═" * 60,
            "SETTLEMENT REPORT",
            "═" * 60,
            f"Source A ({data['source_a']}): {data['source_a_count']} txns, "
            f"${data['source_a_total']:,.2f}",
            f"Source B ({data['source_b']}): {data['source_b_count']} txns, "
            f"${data['source_b_total']:,.2f}",
            f"",
            f"Matched: {data['matched_count']} pairs, ${data['matched_amount']:,.2f}",
            f"Exceptions: {data['exception_count']} items, ${data['exception_amount']:,.2f}",
            f"",
            f"Net Settlement: ${data['net_settlement_amount']:,.2f}",
            f"Direction: {data['net_settlement_direction']}",
        ]

        direction = data["net_settlement_direction"]
        if direction == "balanced":
            lines.append("→ Sources are balanced — no settlement needed")
        elif "_to_" in direction:
            payer, payee = direction.split("_to_")
            lines.append(f"→ {payer} owes {payee} ${data['net_settlement_amount']:,.2f}")

        lines.append("═" * 60)
        return "\n".join(lines)
