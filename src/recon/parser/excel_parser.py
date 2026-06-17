"""Excel (XLSX) file parser."""

import logging
from typing import Any, Optional

from recon.parser.base import BaseParser, ParseResult

logger = logging.getLogger(__name__)


class ExcelParser(BaseParser):
    """Parses Excel (.xlsx, .xls) files via openpyxl."""

    def parse(
        self,
        file_path: str,
        sheet_name: Optional[str] = None,
        header_row: int = 0,
        **kwargs,
    ) -> ParseResult:
        result = ParseResult(source_name=file_path)

        try:
            import openpyxl
        except ImportError:
            result.errors.append("openpyxl is not installed")
            return result

        try:
            wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
        except Exception as e:
            result.errors.append(f"Failed to open workbook: {e}")
            return result

        try:
            if sheet_name:
                if sheet_name not in wb.sheetnames:
                    result.errors.append(
                        f"Sheet '{sheet_name}' not found. Available: {wb.sheetnames}"
                    )
                    wb.close()
                    return result
                ws = wb[sheet_name]
            else:
                ws = wb.active

            rows = list(ws.iter_rows(values_only=True))

            if not rows or len(rows) <= header_row:
                result.errors.append("File is empty or header row out of range")
                wb.close()
                return result

            # Extract headers
            headers = [str(h).strip() if h is not None else f"col_{i}"
                       for i, h in enumerate(rows[header_row])]
            result.columns = headers

            # Parse data rows
            for row_idx, row in enumerate(rows[header_row + 1:], start=header_row + 1):
                record = {}
                for col_idx, value in enumerate(row):
                    if col_idx < len(headers):
                        record[headers[col_idx]] = value
                result.records.append(record)

            result.row_count = len(result.records)
            wb.close()

        except Exception as e:
            result.errors.append(str(e))
            logger.error("Excel parse error for %s: %s", file_path, e)

        return result

    def sniff(self, file_path: str) -> bool:
        return file_path.lower().endswith((".xlsx", ".xls", ".xlsm"))
