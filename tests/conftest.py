"""Shared test fixtures."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


@pytest.fixture
def db_path():
    """Temporary database path."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        path = f.name
    yield path
    # Cleanup
    if os.path.exists(path):
        os.unlink(path)


@pytest.fixture
def db_manager(db_path):
    """Database manager with WAL mode."""
    from recon.storage.database import DatabaseManager

    db = DatabaseManager(db_path)
    db.create_all()
    yield db
    db.dispose()


@pytest.fixture
def session(db_manager):
    """SQLAlchemy session."""
    s = db_manager.get_session()
    yield s
    s.close()


@pytest.fixture
def uow(session):
    """Unit of work."""
    from recon.storage.repository import UnitOfWork

    return UnitOfWork(session)


@pytest.fixture
def fixtures_dir():
    """Path to test fixtures."""
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def bank_csv_path(fixtures_dir):
    """Path to bank statement CSV fixture."""
    return str(fixtures_dir / "bank_statement.csv")


@pytest.fixture
def ledger_csv_path(fixtures_dir):
    """Path to ledger CSV fixture."""
    return str(fixtures_dir / "ledger_data.csv")


@pytest.fixture
def default_rules_path():
    """Path to default rules YAML."""
    return str(Path(__file__).parent.parent / "config" / "default_rules.yaml")
