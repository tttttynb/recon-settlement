"""JSON / JSONL file parser."""

import json
import logging
from typing import Any

from recon.parser.base import BaseParser, ParseResult

logger = logging.getLogger(__name__)


class JSONParser(BaseParser):
    """Parses JSON array or JSONL (newline-delimited JSON) files."""

    def parse(self, file_path: str, **kwargs) -> ParseResult:
        result = ParseResult(source_name=file_path)

        try:
            with open(file_path, "r", encoding="utf-8-sig") as f:
                raw = f.read().strip()

            if not raw:
                result.errors.append("Empty file")
                return result

            # Try JSON array first
            if raw.startswith("["):
                data = json.loads(raw)
                if isinstance(data, list):
                    result.records = data
                    if data and isinstance(data[0], dict):
                        result.columns = list(data[0].keys())
            else:
                # Try JSONL (one JSON object per line)
                lines = raw.split("\n")
                for line in lines:
                    line = line.strip()
                    if line:
                        try:
                            result.records.append(json.loads(line))
                        except json.JSONDecodeError as e:
                            result.errors.append(f"Line parse error: {e}")

            result.row_count = len(result.records)
            if result.records and not result.columns:
                result.columns = list(result.records[0].keys())

        except json.JSONDecodeError as e:
            result.errors.append(f"JSON decode error: {e}")
        except Exception as e:
            result.errors.append(str(e))
            logger.error("JSON parse error for %s: %s", file_path, e)

        return result

    def sniff(self, file_path: str) -> bool:
        return file_path.lower().endswith((".json", ".jsonl"))
