"""Database connection manager with WAL mode support."""

from sqlalchemy import create_engine, Engine, event
from sqlalchemy.orm import Session, sessionmaker

from recon.storage.models import Base


class DatabaseManager:
    """Manages SQLite connection with WAL mode for concurrent access."""

    def __init__(self, db_path: str = "recon.db", echo: bool = False):
        self.db_path = db_path
        self.engine: Engine = create_engine(
            f"sqlite:///{db_path}",
            echo=echo,
            connect_args={"check_same_thread": False},
        )
        self._session_factory = sessionmaker(bind=self.engine)

        # Enable WAL mode on connect
        event.listen(self.engine, "connect", self._set_wal_mode)

    @staticmethod
    def _set_wal_mode(dbapi_connection, connection_record):
        """Enable WAL journal mode and set busy timeout."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

    def create_all(self):
        """Create all tables."""
        Base.metadata.create_all(self.engine)

    def drop_all(self):
        """Drop all tables (for testing)."""
        Base.metadata.drop_all(self.engine)

    def get_session(self) -> Session:
        """Create a new session."""
        return self._session_factory()

    def dispose(self):
        """Dispose the engine."""
        self.engine.dispose()
