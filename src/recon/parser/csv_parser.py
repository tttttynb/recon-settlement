"""CSV / TSV file parser."""

import csv
import logging
from typing import Any, Optional

from recon.parser.base import BaseParser, ParseResult

logger = logging.getLogger(__name__)


class CSVParser(BaseParser):
    """Parses CSV and TSV files."""

    def parse(
        self,
        file_path: str,
        delimiter: str = ",",
        encoding: str = "utf-8-sig",
        header_row: int = 0,
        skip_rows: Optional[list[int]] = None,
        **kwargs,
    ) -> ParseResult:
        skip_set = set(skip_rows or [])
        result = ParseResult(source_name=file_path)

        try:
            with open(file_path, "r", encoding=encoding, newline="") as f:
                # Skip rows before header
                for _ in range(header_row):
                    f.readline()

                reader = csv.DictReader(f, delimiter=delimiter)
                if reader.fieldnames:
                    result.columns = list(reader.fieldnames)

                for i, row in enumerate(reader):
                    if i in skip_set:
                        continue
                    # Strip whitespace from keys and string values
                    cleaned = {}
                    for k, v in row.items():
                        key = k.strip() if k else k
                        val = v.strip() if isinstance(v, str) else v
                        cleaned[key] = val
                    result.records.append(cleaned)
                result.row_count = len(result.records)
        except UnicodeDecodeError as e:
            result.errors.append(f"Encoding error: {e}")
            logger.error("CSV encoding error for %s: %s", file_path, e)
        except Exception as e:
            result.errors.append(str(e))
            logger.error("CSV parse error for %s: %s", file_path, e)

        return result

    def sniff(self, file_path: str) -> bool:
        return file_path.lower().endswith((".csv", ".tsv", ".txt"))
