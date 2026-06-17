"""Base parser interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParseResult:
    """Result of parsing a data file."""
    records: list[dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    columns: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    source_name: str = ""

    @property
    def success(self) -> bool:
        return len(self.errors) == 0


class BaseParser(ABC):
    """Abstract parser for data files."""

    @abstractmethod
    def parse(self, file_path: str, **kwargs) -> ParseResult:
        """Parse a file and return structured records."""
        ...

    @abstractmethod
    def sniff(self, file_path: str) -> bool:
        """Check if this parser can handle the given file."""
        ...
