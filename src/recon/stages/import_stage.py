"""Import stage — parse source files into normalized transactions."""

import json
import logging
from pathlib import Path
from typing import Any

from recon.engine.types import StageContext
from recon.stages.base import BaseStage
from recon.parser.csv_parser import CSVParser
from recon.parser.excel_parser import ExcelParser
from recon.parser.json_parser import JSONParser
from recon.storage.models import Transaction
from recon.storage.repository import UnitOfWork

logger = logging.getLogger(__name__)

PARSER_MAP = {
    "csv": CSVParser(),
    "tsv": CSVParser(),
    "xlsx": ExcelParser(),
    "xls": ExcelParser(),
    "json": JSONParser(),
    "jsonl": JSONParser(),
}


class ImportStage(BaseStage):
    """
    Stage: Import raw data files into the transactions table.

    Config expects:
    {
        "source_name": "bank",
        "file_path": "/path/to/bank_statement.csv",
        "file_type": "csv",       # or "xlsx", "json"
        "parser_options": {}       # delimiter, sheet_name, etc.
    }
    """

    def __init__(self, uow: UnitOfWork):
        super().__init__()
        self.uow = uow

    def execute(self, context: StageContext) -> dict[str, Any]:
        config = context.config
        source_name = config.get("source_name", "unknown")
        file_path = config.get("file_path", "")
        file_type = config.get("file_type", "")

        if not file_path:
            raise ValueError("file_path is required for import stage")

        # Determine parser
        if file_type and file_type in PARSER_MAP:
            parser = PARSER_MAP[file_type]
        else:
            # Auto-detect by extension
            ext = Path(file_path).suffix.lower().lstrip(".")
            parser = PARSER_MAP.get(ext)
            if parser is None:
                raise ValueError(f"No parser found for file type: {ext}")

        parser_opts = config.get("parser_options", {})

        # Parse
        logger.info("Importing from %s (%s)", file_path, type(parser).__name__)
        result = parser.parse(file_path, **parser_opts)

        if not result.success:
            error_msg = "; ".join(result.errors)
            logger.error("Import failed: %s", error_msg)
            raise RuntimeError(f"Import failed: {error_msg}")

        # Convert to Transaction ORM objects
        transactions = []
        for i, record in enumerate(result.records):
            tx = Transaction(
                workflow_id=context.workflow_id,
                source=source_name,
                source_key=record.get("transaction_id") or record.get("reference_number") or str(i),
                raw_data=json.dumps(record, default=str),
                amount=None,  # Will be set after normalization
            )
            self.uow.transactions.insert(tx)
            transactions.append(tx)

        self.uow.commit()

        logger.info(
            "Imported %d records from '%s' (source: %s)",
            len(transactions), file_path, source_name,
        )

        return {
            "records_imported": len(transactions),
            "source_name": source_name,
            "file_path": file_path,
            "columns": result.columns,
        }
