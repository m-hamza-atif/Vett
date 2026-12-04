import json
from typing import Any
from uuid import UUID, uuid4

import psycopg
from fastapi import HTTPException
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb
from pydantic import TypeAdapter

from schemas import EvidenceItem, StudentProfile, VerdictResult
from schemas.workflows import Stage, WorkflowRequest
from services.data_store.src.db import Database
from .security import password_hash

Connection = psycopg.Connection[DictRow]
EVIDENCE: TypeAdapter[list[EvidenceItem]] = TypeAdapter(list[EvidenceItem])
STATUS: TypeAdapter[Stage] = TypeAdapter(Stage)
TERMINAL = {"complete", "failed"}


class Store(Database):
    def register(self, email: str, password: str) -> UUID:
        user = uuid4()
        profile = StudentProfile(user_id=str(user), skills=[], hours_per_week=8, weeks_available=8,
                                 team_size=1, compute="laptop", goal="course_project", interests=[])
        hashed = password_hash(password)
        with self.connect() as db:
            created = db.execute(
                "INSERT INTO users(id,email,password_hash) VALUES (%s,%s,%s) ON CONFLICT(email) DO NOTHING",
                (user, email, hashed),
            )
            if not created.rowcount:
                raise HTTPException(409, "This email is already registered")
            db.execute("INSERT INTO profiles(user_id,fields) VALUES (%s,%s)",
                       (user, Jsonb(profile.model_dump(exclude={"user_id"}))))
        return user

    def credentials(self, email: str) -> DictRow | None:
        with self.connect() as db:
            return db.execute("SELECT id,password_hash FROM users WHERE email=%s", (email,)).fetchone()

    def profile(self, user: UUID, fields: dict[str, Any] | None = None) -> tuple[StudentProfile, int]:
        with self.connect() as db:
            if fields is None:
                row = db.execute("SELECT fields,version FROM profiles WHERE user_id=%s", (user,)).fetchone()
            else:
                row = db.execute(
                    """UPDATE profiles SET fields=%s, version=version + CASE WHEN fields=%s THEN 0 ELSE 1 END
                       WHERE user_id=%s RETURNING fields,version""",
                    (Jsonb(fields), Jsonb(fields), user),
                ).fetchone()
        if row is None:
            raise HTTPException(401, "Unknown account")
        return StudentProfile(user_id=str(user), **row["fields"]), row["version"]

    @staticmethod
    def owned_run(db: Connection, user: UUID, run: UUID, *, lock: bool = False) -> DictRow:
        query = "SELECT * FROM runs WHERE user_id=%s AND id=%s"
        if lock:
            query += " FOR UPDATE"
        row = db.execute(query, (user, run)).fetchone()
        if row is None:
            raise HTTPException(404, "Run not found")
        return row

    @staticmethod
    def owned_idea(db: Connection, user: UUID, idea: UUID, *, lock: bool = False) -> DictRow:
        query = "SELECT * FROM ideas WHERE user_id=%s AND id=%s"
        if lock:
            query += " FOR UPDATE"
        row = db.execute(query, (user, idea)).fetchone()
        if row is None:
            raise HTTPException(404, "Idea not found")
        return row

    @staticmethod
    def allocate(db: Connection, user: UUID, idea: UUID, title: str) -> int:
        db.execute("INSERT INTO ideas(user_id,id,title) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                   (user, idea, title))
        row = db.execute(
            """UPDATE ideas SET next_version=next_version+1 WHERE user_id=%s AND id=%s
               RETURNING next_version-1 AS version""", (user, idea),
        ).fetchone()
        assert row is not None
        return row["version"]

    def create_run(self, user: UUID, mode: str, text: str, idea: UUID | None = None) -> tuple[UUID, WorkflowRequest]:
        profile, revision = self.profile(user)
        run_id = uuid4()
        with self.connect() as db:
            version = 1
            if idea is not None:
                self.owned_idea(db, user, idea, lock=True)
                latest = db.execute(
                    """SELECT idea_text FROM idea_versions WHERE user_id=%s AND idea_id=%s
                       ORDER BY version DESC LIMIT 1""", (user, idea),
                ).fetchone()
                if latest is None:
                    raise HTTPException(409, "Idea has no completed version")
                text = latest["idea_text"] + "\n\nProposed change: " + text
                if len(text) > 6000:
                    raise HTTPException(422, "The changed idea exceeds 6000 characters")
                version = self.allocate(db, user, idea, text[:120])
            elif mode == "validate":
                idea = uuid4()
            request = WorkflowRequest(profile=profile, profile_version=revision, idea_id=str(idea) if idea else None,
                                      version=version, niche=text if mode == "discover" else "",
                                      idea=text if mode == "validate" else "")
            db.execute(
                """INSERT INTO runs(id,user_id,mode,request,profile_version,status,next_check)
                   VALUES (%s,%s,%s,%s,%s,'queued',now()+interval '10 seconds')""",
                (run_id, user, mode, Jsonb(request.model_dump(mode="json")), revision),
            )
        return run_id, request

    def active(self) -> list[tuple[UUID, UUID]]:
        with self.connect() as db:
            return [(row["user_id"], row["id"]) for row in db.execute(
                """WITH due AS (
                       SELECT id FROM runs WHERE status NOT IN ('complete','failed') AND next_check<=now()
                       ORDER BY next_check LIMIT 24 FOR UPDATE SKIP LOCKED
                   ) UPDATE runs SET next_check=now()+interval '8 seconds' FROM due
                     WHERE runs.id=due.id RETURNING runs.user_id,runs.id"""
            )]

    def save_status(self, user: UUID, run_id: UUID, snapshot: dict[str, Any]) -> dict[str, Any]:
        stage = STATUS.validate_python(snapshot["status"])
        with self.connect() as db:
            run = self.owned_run(db, user, run_id, lock=True)
            if run["status"] in TERMINAL:
                return run["result"]
            stored = {**snapshot, "run_id": str(run_id)}
            if stage == "complete":
                by_idea = snapshot.get("evidence_by_idea", {})
                incoming = [VerdictResult.model_validate(item) for item in snapshot.get("verdicts", [])]
                versions = {}
                for verdict in sorted(incoming, key=lambda item: item.idea_id):
                    if verdict.run_id != str(run_id):
                        raise ValueError("Verdict belongs to another run")
                    raw_evidence = by_idea.get(verdict.idea_id, [])
                    evidence = EVIDENCE.dump_python(EVIDENCE.validate_python(raw_evidence), mode="json")
                    idea = self.idea_text(db, run, verdict, snapshot.get("proposals", []))
                    reserved = run["request"]["version"] if run["request"]["idea_id"] == verdict.idea_id else None
                    versions[verdict.idea_id] = self.save_verdict(db, run, verdict, evidence, idea, reserved)
                stored["verdicts"] = [versions[item.idea_id] for item in incoming]
            db.execute("UPDATE runs SET status=%s,result=%s,updated_at=now() WHERE id=%s",
                       (stage, Jsonb(stored), run_id))
            return stored

    @staticmethod
    def idea_text(db: Connection, run: DictRow, verdict: VerdictResult, proposals: list[dict]) -> str:
        if run["mode"] == "validate":
            answer = db.execute(
                """SELECT content FROM conversations WHERE run_id=%s AND kind='answer' AND delivered
                   ORDER BY id DESC LIMIT 1""", (run["id"],),
            ).fetchone()
            idea = run["request"]["idea"]
            return idea if answer is None else f'{idea}\n{answer["content"]["answer"]}'
        from uuid import NAMESPACE_URL, uuid5

        for proposal in proposals:
            text = f'{proposal["name"]}: {proposal["description"]}'
            if str(uuid5(NAMESPACE_URL, text)) == verdict.idea_id:
                return text
        raise ValueError("Discover verdict does not match a proposal")

    def save_verdict(self, db: Connection, run: DictRow, verdict: VerdictResult, evidence: list[dict],
                     idea_text: str, reserved: int | None = None) -> dict[str, Any]:
        user, idea = run["user_id"], UUID(verdict.idea_id)
        version = reserved or self.allocate(db, user, idea, idea_text[:120])
        if reserved == 1:
            db.execute(
                """INSERT INTO ideas(user_id,id,title,next_version) VALUES (%s,%s,%s,2)
                   ON CONFLICT DO NOTHING""", (user, idea, idea_text[:120]),
            )
        db.execute(
            """INSERT INTO idea_versions(user_id,idea_id,version,run_id,upstream_version,idea_text)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (user, idea, version, run["id"], verdict.version, idea_text),
        )
        result = verdict.model_copy(update={"version": version}).model_dump(mode="json")
        db.execute(
            "INSERT INTO verdicts(user_id,idea_id,version,label,result,evidence) VALUES (%s,%s,%s,%s,%s,%s)",
            (user, idea, version, verdict.verdict, Jsonb(result), Jsonb(evidence)),
        )
        with db.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO dimension_scores(user_id,idea_id,version,dimension,result) VALUES (%s,%s,%s,%s,%s)",
                [(user, idea, version, score.dimension, Jsonb(score.model_dump(mode="json")))
                 for score in verdict.scores],
            )
        return result

    @staticmethod
    def run_idea(db: Connection, user: UUID, run: UUID, idea: UUID) -> DictRow:
        row = db.execute(
            """SELECT iv.*,v.result,v.evidence FROM idea_versions iv JOIN verdicts v USING(user_id,idea_id,version)
               WHERE iv.user_id=%s AND iv.run_id=%s AND iv.idea_id=%s ORDER BY version DESC LIMIT 1""",
            (user, run, idea),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Idea was not validated in this run")
        return row

    def update_challenge(self, db: Connection, run: DictRow, previous: DictRow,
                         returned: VerdictResult) -> dict[str, Any]:
        if returned.idea_id != str(previous["idea_id"]) or returned.run_id != str(run["id"]):
            raise ValueError("Challenge returned an unrelated verdict")
        if returned.version <= previous["upstream_version"]:
            return previous["result"]
        result = self.save_verdict(db, run, returned, previous["evidence"], previous["idea_text"])
        status = run["result"]
        status["verdicts"] = [result if item["idea_id"] == returned.idea_id else item for item in status["verdicts"]]
        db.execute("UPDATE runs SET result=%s,updated_at=now() WHERE id=%s", (Jsonb(status), run["id"]))
        return result

    def summaries(self, user: UUID) -> list[DictRow]:
        with self.connect() as db:
            return db.execute(
                """SELECT id AS idea_id,title FROM ideas i WHERE user_id=%s AND EXISTS
                   (SELECT 1 FROM verdicts v WHERE v.user_id=i.user_id AND v.idea_id=i.id)
                   ORDER BY created_at DESC,id""", (user,),
            ).fetchall()

    def history(self, user: UUID, ideas: list[UUID], *, latest: bool = False) -> tuple[int, list[DictRow]]:
        _, revision = self.profile(user)
        with self.connect() as db:
            rows = []
            for idea in ideas:
                self.owned_idea(db, user, idea)
                sql = """SELECT result,evidence FROM verdicts WHERE user_id=%s AND idea_id=%s ORDER BY version DESC"""
                found = db.execute(sql + (" LIMIT 1" if latest else ""), (user, idea)).fetchall()
                if not found:
                    raise HTTPException(404, "No completed verdict")
                rows.extend(found)
        return revision, rows

    def save_event(self, run: UUID, event_id: int, frame: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO run_events VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (run, event_id, frame))

    def events_after(self, run: UUID, offset: int) -> list[DictRow]:
        with self.connect() as db:
            return db.execute(
                "SELECT event_id,frame FROM run_events WHERE run_id=%s AND event_id>%s ORDER BY event_id",
                (run, offset),
            ).fetchall()

    def conversation(self, db: Connection, run: UUID, kind: str, data: dict[str, Any]) -> int:
        row = db.execute(
            "INSERT INTO conversations(run_id,kind,content) VALUES (%s,%s,%s) RETURNING id",
            (run, kind, Jsonb(data)),
        ).fetchone()
        assert row is not None
        return row["id"]


def sse(event_id: int, event: str, payload: dict[str, Any]) -> str:
    return f"id: {event_id}\nevent: {event}\ndata: {json.dumps(payload)}\n\n"
