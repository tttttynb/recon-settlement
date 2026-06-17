"""Exception tracker — records unmatched and problematic transactions."""

import json
import logging
from typing import Any, Optional

from recon.storage.models import ExceptionRecord
from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)


class ExceptionTracker:
    """Tracks and manages reconciliation exceptions."""

    def __init__(self, uow: UnitOfWork):
        self.uow = uow

    def record_unmatched(
        self,
        workflow_id: int,
        unmatched: list[dict[str, Any]],
        source: str,
    ) -> list[ExceptionRecord]:
        """Record unmatched transactions as exceptions."""
        records = []
        for tx in unmatched:
            exc = ExceptionRecord(
                workflow_id=workflow_id,
                transaction_id=tx.get("id"),
                source=source,
                exception_type="no_match",
                reason=f"Transaction from '{source}' has no matching counterpart",
                details=json.dumps({
                    "amount": tx.get("amount"),
                    "date": tx.get("transaction_date"),
                    "entity": tx.get("entity_name"),
                    "transaction_id": tx.get("transaction_id"),
                }),
                status="open",
            )
            self.uow.exceptions.insert(exc)
            records.append(exc)

        logger.info("Recorded %d unmatched exceptions for source '%s'", len(records), source)
        return records

    def record_low_confidence(
        self,
        workflow_id: int,
        tx: dict[str, Any],
        source: str,
        best_score: float,
    ) -> ExceptionRecord:
        """Record a low-confidence match as an exception for review."""
        exc = ExceptionRecord(
            workflow_id=workflow_id,
            transaction_id=tx.get("id"),
            source=source,
            exception_type="low_confidence",
            reason=f"Best match score {best_score:.2f} is below confirmation threshold",
            confidence_score=best_score,
            details=json.dumps(tx.get("_extra_fields", {})),
            status="open",
        )
        self.uow.exceptions.insert(exc)
        return exc

    def record_validation_errors(
        self,
        workflow_id: int,
        records: list[dict[str, Any]],
    ) -> list[ExceptionRecord]:
        """Record validation errors as exceptions."""
        records_list = []
        for tx in records:
            errors = tx.get("_validation_errors", [])
            if not errors:
                continue
            exc = ExceptionRecord(
                workflow_id=workflow_id,
                transaction_id=tx.get("id"),
                source=tx.get("_source_name", "unknown"),
                exception_type="validation_error",
                reason=f"Validation errors: {json.dumps(errors)}",
                details=json.dumps(tx),
                status="open",
            )
            self.uow.exceptions.insert(exc)
            records_list.append(exc)

        logger.info("Recorded %d validation exceptions", len(records_list))
        return records_list

    def resolve(
        self, exc_id: int, resolution_type: str, notes: str = ""
    ):
        """Resolve an exception."""
        self.uow.exceptions.update_status(
            exc_id, "resolved", resolution_type=resolution_type, resolution_notes=notes,
        )

    def escalate(self, exc_id: int):
        """Escalate an exception."""
        self.uow.exceptions.update_status(exc_id, "escalated")
