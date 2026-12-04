import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

import httpx
import jwt
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from psycopg.types.json import Jsonb
from redis.exceptions import RedisError

from schemas import Dimension, StudentProfile, VerdictResult
from schemas.workflows import Budget, ChallengeRequest
from .cache import Cache
from .security import Credentials, identify, issue, jwt_secret, verify_password
from .store import TERMINAL, Store, sse

LOG = logging.getLogger(__name__)
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
IdeaText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]


class Discover(BaseModel):
    niche: ShortText


class Validate(BaseModel):
    idea: IdeaText


class WhatIf(BaseModel):
    change: IdeaText


class Answer(BaseModel):
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]


class Approval(BaseModel):
    approve: bool
    budget: Budget | None = None


class Challenge(BaseModel):
    run_id: UUID
    dimension: Dimension
    claim: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class EditableProfile(StudentProfile):
    user_id: str = ""
    skills: list[ShortText] = Field(max_length=100)
    interests: list[ShortText] = Field(max_length=100)
    hours_per_week: int = Field(gt=0, le=168)
    weeks_available: int = Field(gt=0, le=520)
    team_size: int = Field(gt=0, le=100)


def default_status(run: UUID, status: str, error: str | None = None) -> dict[str, Any]:
    return {"run_id": str(run), "status": status, "error": error, "proposals": [], "verdicts": [],
            "evidence_by_idea": {}, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}


def create_app(store: Store | None = None, cache: Cache | None = None,
               downstream: httpx.Client | None = None, streaming: httpx.AsyncClient | None = None,
               *, background: bool = True) -> FastAPI:
    store = store or Store()
    cache = cache or Cache()
    http = downstream or httpx.Client(timeout=8, trust_env=False)
    stream_http = streaming or httpx.AsyncClient(timeout=httpx.Timeout(15, connect=4), trust_env=False)

    def upstream(path: str) -> str:
        return os.getenv("ORCHESTRATOR_URL", "").rstrip("/") + path

    def send(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = http.request(method, upstream(path), **kwargs)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Expected a workflow object")
            return payload
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (404, 409, 422):
                try:
                    detail = exc.response.json().get("detail")
                except ValueError:
                    detail = None
                raise HTTPException(exc.response.status_code,
                                    detail if isinstance(detail, str) else "Workflow request rejected") from exc
            raise HTTPException(502, "Orchestrator request failed") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(503, "Orchestrator unavailable") from exc

    def refresh(user: UUID, run: UUID) -> dict[str, Any]:
        with store.connect() as db:
            record = store.owned_run(db, user, run)
        if record["status"] in TERMINAL:
            return record["result"]
        try:
            result = send("GET", f"/workflows/{run}")
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            from datetime import UTC, datetime, timedelta

            # A newly reserved run may still be reaching the orchestrator.
            if datetime.now(UTC) - record["created_at"] < timedelta(seconds=20):
                return record["result"] or default_status(run, record["status"])
            result = default_status(run, "failed", "Active workflow state is no longer available")
        return store.save_status(user, run, result)

    async def reconcile() -> None:
        while True:
            try:
                for user, run in await asyncio.to_thread(store.active):
                    try:
                        await asyncio.to_thread(refresh, user, run)
                    except HTTPException:
                        continue
            except (psycopg.Error, ValueError, KeyError):
                LOG.warning("Could not reconcile workflow status", exc_info=True)
            await asyncio.sleep(3)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        jwt_secret()
        await asyncio.to_thread(store.migrate)
        worker = asyncio.create_task(reconcile()) if background else None
        try:
            yield
        finally:
            if worker is not None:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            if streaming is None:
                await stream_http.aclose()
            if downstream is None:
                http.close()

    app = FastAPI(title="Vett Gateway", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": item["loc"], "type": item["type"], "msg": item["msg"]} for item in error.errors()
        ]})

    def identity(authorization: Annotated[str, Header()] = "") -> UUID:
        scheme, _, token = authorization.partition(" ")
        try:
            if scheme.casefold() != "bearer":
                raise ValueError("Expected bearer token")
            user = identify(token)
        except (jwt.InvalidTokenError, ValueError) as exc:
            raise HTTPException(401, "Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"}) from exc
        cache.limit("user", str(user), int(os.getenv("VETT_USER_RATE_LIMIT", "120")))
        return user

    User = Annotated[UUID, Depends(identity)]

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        try:
            with store.connect() as db, cache.redis as redis:
                db.execute("SELECT id FROM runs LIMIT 1")
                redis.ping()
            send("GET", "/ready")
        except (psycopg.Error, RedisError, OSError, RuntimeError, KeyError, HTTPException) as exc:
            raise HTTPException(503, "Gateway dependencies are unavailable") from exc
        return {"status": "ready"}

    def auth_limit(request: Request, email: str) -> None:
        client = request.client.host if request.client else "unknown"
        cache.limit("auth-ip", client, 30)
        cache.limit("auth-email", email, 8)

    @app.post("/auth/register", status_code=201)
    def register(body: Credentials, request: Request) -> dict[str, str]:
        auth_limit(request, body.email)
        return {"access_token": issue(store.register(body.email, body.password))}

    @app.post("/auth/login")
    def login(body: Credentials, request: Request) -> dict[str, str]:
        auth_limit(request, body.email)
        row = store.credentials(body.email)
        if not verify_password(body.password, row["password_hash"] if row else None) or row is None:
            raise HTTPException(401, "Invalid email or password")
        return {"access_token": issue(row["id"])}

    @app.get("/profile")
    def get_profile(user: User) -> StudentProfile:
        return store.profile(user)[0]

    @app.put("/profile")
    def put_profile(user: User, body: EditableProfile) -> StudentProfile:
        return store.profile(user, body.model_dump(exclude={"user_id"}))[0]

    def start(user: UUID, mode: str, text: str, idea: UUID | None = None) -> dict[str, str]:
        run, workflow = store.create_run(user, mode, text, idea)
        try:
            result = send("POST", f"/workflows/{mode}", json=workflow.model_dump(mode="json"),
                          headers={"X-Vett-Run-ID": str(run)})
            if result.get("run_id") != str(run):
                raise HTTPException(502, "Orchestrator returned an unexpected run ID")
        except HTTPException as exc:
            if exc.status_code in (404, 409, 422):
                store.save_status(user, run, default_status(run, "failed", str(exc.detail)))
                raise
            # A response timeout is ambiguous. Return the reserved ID and reconcile by ID.
        return {"run_id": str(run)}

    @app.post("/discover", status_code=202)
    def discover(user: User, body: Discover) -> dict[str, str]:
        return start(user, "discover", body.niche)

    @app.post("/validate", status_code=202)
    def validate(user: User, body: Validate) -> dict[str, str]:
        return start(user, "validate", body.idea)

    @app.get("/runs/{run_id}")
    def run_status(user: User, run_id: UUID) -> dict[str, Any]:
        return refresh(user, run_id)

    @app.get("/runs/{run_id}/events")
    async def events(user: User, run_id: UUID, after: Annotated[int, Query(ge=0, le=2**63-1)] = 0,
                     last_event_id: Annotated[str, Header(max_length=19)] = "") -> StreamingResponse:
        def owned() -> dict:
            with store.connect() as db:
                return store.owned_run(db, user, run_id)

        initial = await asyncio.to_thread(owned)
        if last_event_id and (not last_event_id.isascii() or not last_event_id.isdecimal()
                              or int(last_event_id) > 2**63-1):
            raise HTTPException(422, "Invalid Last-Event-ID")
        offset = max(after, int(last_event_id) if last_event_id else 0)

        async def forward() -> AsyncIterator[str]:
            nonlocal offset
            try:
                async with stream_http.stream("GET", upstream(f"/workflows/{run_id}/events"),
                                              params={"after": offset}) as response:
                    response.raise_for_status()
                    lines: list[str] = []
                    event_id = None
                    event = ""
                    async for line in response.aiter_lines():
                        if line:
                            lines.append(line)
                            if line.startswith("id:"):
                                event_id = int(line[3:])
                            if line.startswith("event:"):
                                event = line[6:].strip()
                            continue
                        frame = "\n".join(lines) + "\n\n"
                        if event == "complete":
                            final = await asyncio.to_thread(refresh, user, run_id)
                            if event_id is not None:
                                frame = sse(event_id, event, {"event": event, "run_id": str(run_id),
                                            "verdicts": final["verdicts"], "proposals": final["proposals"]})
                        if event_id is None:
                            if lines:
                                yield frame
                        elif event_id > offset:
                            await asyncio.to_thread(store.save_event, run_id, event_id, frame)
                            offset = event_id
                            yield frame
                        lines, event_id, event = [], None, ""
                    await asyncio.to_thread(refresh, user, run_id)
                    return
            except (httpx.HTTPError, psycopg.Error, HTTPException, ValueError):
                for row in await asyncio.to_thread(store.events_after, run_id, offset):
                    offset = row["event_id"]
                    yield row["frame"]
                record = await asyncio.to_thread(owned)
                if record["status"] not in TERMINAL:
                    try:
                        await asyncio.to_thread(refresh, user, run_id)
                    except HTTPException:
                        pass
                    record = await asyncio.to_thread(owned)
                if record["status"] in TERMINAL:
                    all_events = await asyncio.to_thread(store.events_after, run_id, 0)
                    if not any(f'event: {record["status"]}\n' in row["frame"] for row in all_events):
                        event_id = (all_events[-1]["event_id"] if all_events else 0) + 1
                        if event_id > offset:
                            yield sse(event_id, record["status"], {"event": record["status"], **record["result"]})
                elif initial["status"] not in TERMINAL:
                    yield 'event: stream_error\ndata: {"detail":"Live events unavailable. Reconnect to retry."}\n\n'

        return StreamingResponse(forward(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    def resume(user: UUID, run: UUID, kind: str, data: dict[str, Any]) -> dict[str, Any]:
        with store.connect() as db:
            record = store.owned_run(db, user, run, lock=True)
            if record["status"] in TERMINAL:
                raise HTTPException(409, "Run is already finished")
            if kind == "answer":
                conversation = store.conversation(db, run, kind, data)
                approval = None
            else:
                approval = db.execute("INSERT INTO approvals(run_id,approved,budget) VALUES (%s,%s,%s) RETURNING id",
                                      (run, data["approve"], Jsonb(data.get("budget")))).fetchone()
                conversation = None
            try:
                reply = send("POST", f"/workflows/resume/{run}", json=data)
            except HTTPException as exc:
                failure = exc
            else:
                if conversation is not None:
                    db.execute("UPDATE conversations SET delivered=true WHERE id=%s", (conversation,))
                if approval is not None:
                    db.execute("UPDATE approvals SET delivered=true WHERE id=%s", (approval["id"],))
                return reply
        raise failure

    @app.post("/runs/{run_id}/answer", status_code=202)
    def answer(user: User, run_id: UUID, body: Answer) -> dict[str, Any]:
        return resume(user, run_id, "answer", body.model_dump())

    @app.post("/runs/{run_id}/approve", status_code=202)
    def approve(user: User, run_id: UUID, body: Approval) -> dict[str, Any]:
        return resume(user, run_id, "approval", body.model_dump(exclude_none=True))

    @app.get("/ideas")
    def ideas(user: User) -> list[dict]:
        return store.summaries(user)

    def history(user: UUID, ids: list[UUID], latest: bool = False) -> list[dict]:
        revision, rows = store.history(user, ids, latest=latest)
        return [cache.verdict(user, revision, row) for row in rows]

    @app.get("/ideas/compare")
    def compare(user: User, ids: Annotated[str, Query(max_length=73)]) -> list[dict]:
        try:
            selected = [UUID(item.strip()) for item in ids.split(",")]
        except ValueError as exc:
            raise HTTPException(422, "Supply two valid idea IDs") from exc
        if len(selected) != 2 or selected[0] == selected[1]:
            raise HTTPException(422, "Supply two distinct idea IDs")
        return history(user, selected, latest=True)

    @app.get("/ideas/{idea_id}/versions")
    def versions(user: User, idea_id: UUID) -> list[dict]:
        return history(user, [idea_id])

    @app.post("/ideas/{idea_id}/whatif", status_code=202)
    def whatif(user: User, idea_id: UUID, body: WhatIf) -> dict[str, str]:
        return start(user, "validate", body.change, idea_id)

    @app.post("/ideas/{idea_id}/challenge")
    def challenge(user: User, idea_id: UUID, body: Challenge) -> dict[str, Any]:
        refresh(user, body.run_id)
        with store.connect() as db:
            run = store.owned_run(db, user, body.run_id, lock=True)
            previous = store.run_idea(db, user, body.run_id, idea_id)
            store.owned_idea(db, user, idea_id, lock=True)
            try:
                status = send("GET", f"/workflows/{body.run_id}")
            except HTTPException as exc:
                if exc.status_code == 404:
                    raise HTTPException(409, "Challenge context is no longer available") from exc
                raise
            for item in status.get("verdicts", []):
                if item.get("idea_id") == str(idea_id):
                    store.update_challenge(db, run, previous, VerdictResult.model_validate(item))
            previous = store.run_idea(db, user, body.run_id, idea_id)
            payload = ChallengeRequest(run_id=str(body.run_id), idea_id=str(idea_id),
                                       dimension=body.dimension, claim=body.claim)
            returned = send("POST", "/workflows/challenge", json=payload.model_dump(mode="json"), timeout=420)
            return store.update_challenge(db, run, previous, VerdictResult.model_validate(returned))

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> PlainTextResponse:
        with store.connect() as db:
            rows = db.execute("SELECT status,count(*) AS count FROM runs GROUP BY status ORDER BY status").fetchall()
        lines = ["# TYPE vett_gateway_runs gauge"]
        lines.extend('vett_gateway_runs{status="%s"} %d' % (row["status"], row["count"]) for row in rows)
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    return app


app = create_app()
