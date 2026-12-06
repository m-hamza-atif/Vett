import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import UUID

from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from schemas import TraceRecord
from schemas.telemetry import redact
from services.data_store.src.db import Database

ORDER = "ORDER BY CASE WHEN step_id ~ '^[0-9]{1,18}$' THEN step_id::bigint END NULLS LAST, observed_at, step_id"


class Traces(Database):
    def __init__(self, dsn: str | None = None, directory: Path | None = None) -> None:
        super().__init__(dsn)
        self.directory = directory or Path(os.getenv("TRACE_DIR", "data/traces"))

    def ingest(self, record: TraceRecord) -> bool:
        run = UUID(record.run_id)
        payload = redact(record.model_dump(mode="json"))
        with self.connect() as db:
            db.execute("INSERT INTO trace_exports(run_id) VALUES (%s) ON CONFLICT DO NOTHING", (run,))
            db.execute("SELECT run_id FROM trace_exports WHERE run_id=%s FOR UPDATE", (run,))
            result = db.execute(
                """INSERT INTO traces_index(run_id,step_id,observed_at,record) VALUES (%s,%s,%s,%s)
                   ON CONFLICT DO NOTHING""", (run, record.step_id, record.ts, Jsonb(payload)),
            )
            if result.rowcount:
                db.execute("UPDATE trace_exports SET pending=true WHERE run_id=%s", (run,))
        self.materialize(run)
        return bool(result.rowcount)

    def materialize(self, run: UUID) -> None:
        with self.connect() as db:
            row = db.execute("SELECT pending FROM trace_exports WHERE run_id=%s FOR UPDATE", (run,)).fetchone()
            if row is None:
                return
            output = self.directory / f"{run}.jsonl"
            if not row["pending"] and output.is_file():
                return
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with NamedTemporaryFile("w", dir=self.directory, encoding="utf-8", delete=False) as handle:
                    temporary = Path(handle.name)
                    sql = "SELECT record::text AS line FROM traces_index WHERE run_id=%s " + ORDER
                    for trace in db.execute(sql, (run,)):
                        handle.write(trace["line"] + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, output)
                db.execute("UPDATE trace_exports SET pending=false WHERE run_id=%s", (run,))
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)

    def repair(self) -> None:
        with self.connect() as db:
            pending = db.execute("SELECT run_id FROM trace_exports WHERE pending ORDER BY run_id LIMIT 100").fetchall()
        for row in pending:
            self.materialize(row["run_id"])

    def list(self, run: UUID) -> list[TraceRecord]:
        with self.connect() as db:
            return [TraceRecord.model_validate(row["record"]) for row in db.execute(
                "SELECT record FROM traces_index WHERE run_id=%s " + ORDER, (run,),
            )]

    def baseline(self, kind: str, payload: dict[str, Any], source: str) -> DictRow:
        with self.connect() as db:
            db.execute(
                """INSERT INTO drift_baselines(kind,provenance,payload) VALUES (%s,%s,%s)
                   ON CONFLICT DO NOTHING""", (kind, source, Jsonb(payload)),
            )
            row = db.execute("SELECT * FROM drift_baselines WHERE kind=%s", (kind,)).fetchone()
            assert row is not None
            return row
