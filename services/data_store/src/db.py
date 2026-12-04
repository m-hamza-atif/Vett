import os
from pathlib import Path

import psycopg
from psycopg.rows import DictRow, dict_row

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


class Database:
    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn

    def connect(self) -> psycopg.Connection[DictRow]:
        dsn = self.dsn or os.getenv("VETT_POSTGRES_DSN") or os.getenv("POSTGRES_DSN")
        if not dsn:
            raise RuntimeError("PostgreSQL DSN is missing")
        return psycopg.connect(dsn, connect_timeout=4, row_factory=dict_row)

    def migrate(self) -> None:
        with self.connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(904243014)")
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
            applied = {row["name"] for row in db.execute("SELECT name FROM schema_migrations")}
            for path in sorted(MIGRATIONS.glob("*.sql")):
                if path.name not in applied:
                    db.execute(path.read_text(encoding="utf-8"))
                    db.execute("INSERT INTO schema_migrations VALUES (%s)", (path.name,))
