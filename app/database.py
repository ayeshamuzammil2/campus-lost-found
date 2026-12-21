"""PostgreSQL access: connection pool, schema bootstrap and small query helpers."""
import logging
import sys
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

log = logging.getLogger("campusfinder.db")


class Database:
    """Thin wrapper around a psycopg connection pool (rows are returned as dicts)."""

    def __init__(self, url: str):
        self.url = url
        self.pool: ConnectionPool | None = None

    # ---- lifecycle -------------------------------------------------------------------------
    def bootstrap(self) -> None:
        """Create the extension, tables, functions, triggers and views (idempotent)."""
        try:
            with psycopg.connect(self.url, autocommit=True, connect_timeout=5) as conn:
                for sql_file in sorted(settings.sql_dir.glob("*.sql")):
                    log.info("Applying %s", sql_file.name)
                    conn.execute(sql_file.read_text(encoding="utf-8"))
        except psycopg.OperationalError as exc:
            print("\n[ERROR] Could not connect to PostgreSQL.\n"
                  f"        {str(exc).strip()}\n\n"
                  "        1) Is the database running?   ->  docker compose up -d\n"
                  "        2) Does DATABASE_URL in .env match docker-compose.yml (port 5433)?\n", file=sys.stderr)
            raise SystemExit(1)
        except (psycopg.errors.FeatureNotSupported, psycopg.errors.UndefinedFile):
            print("\n[ERROR] The 'vector' extension is not installed in this PostgreSQL server.\n"
                  "        Use the provided Docker image (pgvector/pgvector:pg16): docker compose up -d\n",
                  file=sys.stderr)
            raise SystemExit(1)

    def open(self) -> None:
        self.pool = ConnectionPool(
            self.url, min_size=1, max_size=10, open=True,
            kwargs={"row_factory": dict_row}, timeout=10,
        )

    def close(self) -> None:
        if self.pool:
            self.pool.close()

    # ---- helpers ---------------------------------------------------------------------------
    @contextmanager
    def connection(self):
        """Yield a connection. The transaction commits on success and rolls back on any error."""
        assert self.pool is not None, "Database pool is not open"
        with self.pool.connection() as conn:
            yield conn

    def fetch_all(self, sql: str, params=None) -> list[dict]:
        with self.connection() as conn:
            return conn.execute(sql, params).fetchall()

    def fetch_one(self, sql: str, params=None) -> dict | None:
        with self.connection() as conn:
            return conn.execute(sql, params).fetchone()

    def execute(self, sql: str, params=None) -> int:
        with self.connection() as conn:
            return conn.execute(sql, params).rowcount


db = Database(settings.database_url)


def db_message(exc: Exception) -> str:
    """Return the human-readable text of an error raised with RAISE EXCEPTION in PL/pgSQL."""
    diag = getattr(exc, "diag", None)
    if diag is not None and diag.message_primary:
        return diag.message_primary
    return "The database rejected this request."
