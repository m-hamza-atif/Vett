import asyncio
import base64
import binascii
import hmac
import logging
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

import httpx
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse

from schemas import TraceRecord
from .observability import drift, prometheus, report
from .replay import replay
from .store import Traces

LOG = logging.getLogger(__name__)
STEP = re.compile(r"[a-zA-Z0-9._:-]{1,100}")
SNAPSHOT = Path(os.getenv("AGENTOPS_SNAPSHOT_PATH") or Path(__file__).resolve().parents[3] / "data/cards_snapshot.jsonl")


def key(name: str) -> str:
    value = os.getenv(name, "")
    if len(value.encode()) < 32:
        raise RuntimeError(f"{name} must contain at least 32 bytes")
    return value


def writer(authorization: Annotated[str, Header()] = "") -> None:
    scheme, _, value = authorization.partition(" ")
    if scheme.casefold() != "bearer" or not hmac.compare_digest(value.encode(), key("AGENTOPS_TOKEN").encode()):
        raise HTTPException(401, "AgenticOps ingestion credentials required", headers={"WWW-Authenticate": "Bearer"})


def operator(authorization: Annotated[str, Header()] = "") -> None:
    scheme, _, value = authorization.partition(" ")
    if scheme.casefold() == "basic":
        try:
            username, _, password = base64.b64decode(value, validate=True).decode().partition(":")
            value = password if username == "ops" else ""
        except (UnicodeError, binascii.Error):
            value = ""
    elif scheme.casefold() != "bearer":
        value = ""
    if not hmac.compare_digest(value.encode(), key("AGENTOPS_OPERATOR_TOKEN").encode()):
        raise HTTPException(401, "Operator credentials required",
                            headers={"WWW-Authenticate": 'Basic realm="Vett AgenticOps", charset="UTF-8"'})


def page(stats: dict[str, Any]) -> str:
    def display(value: Any, fmt: str = "{}") -> str:
        return "Unavailable" if value is None else escape(fmt.format(value))

    def table(title: str, headers: list[str], rows: list[list[str]]) -> str:
        heading = "".join(f'<th scope="col">{value}</th>' for value in headers)
        body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
        return (f"<section><h2>{title}</h2><table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table></section>"
                if body else f"<section><h2>{title}</h2><p>No observations yet.</p></section>")

    cards = {
        "Cost per verdict": display(stats["cost_per_verdict_usd"], "${:.6f}"),
        "Retrieval cache hit rate": display(stats["cache_hit_rate"], "{:.1%}"),
        "Input tokens": display(stats["tokens_in"], "{:,}"),
        "Output tokens": display(stats["tokens_out"], "{:,}"),
        "Hosted scorer fallbacks": display(stats["model_fallbacks"], "{:,}"),
        "Blocked prompt injections": display(stats["blocked_inputs"] + stats["blocked_evidence"], "{:,}"),
        "Budget decisions": escape(", ".join(f"{name} {value}" for name, value in sorted(stats["approvals"].items())))
        or "No recorded decisions",
        "Recorded workflow runs": display(sum(stats["runs"].values()), "{:,}"),
    }
    tiles = "".join(f"<div><dt>{name}</dt><dd>{value}</dd></div>" for name, value in cards.items())
    runs = table("Run status", ["Status", "Runs"], [[escape(name), str(value)] for name, value in
                                                    sorted(stats["runs"].items())])
    agents = table("Agent activity", ["Agent", "Calls", "Errors", "Mean latency (ms)", "Tokens in", "Tokens out"],
                   [[display(row["name"]), display(row["calls"]), display(row["errors"]),
                     display(row["latency_ms"], "{:,.1f}"), display(row["tokens_in"]), display(row["tokens_out"])]
                    for row in stats["agents"]])
    tools = table("Tool activity", ["Tool", "Calls", "Errors"],
                  [[display(row["name"]), display(row["calls"]), display(row["errors"])] for row in stats["tools"]])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vett AgenticOps</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f7f6;color:#172d29;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:1120px;margin:auto;padding:clamp(1rem,4vw,3rem)}}header{{display:flex;align-items:baseline;
justify-content:space-between;gap:1rem;flex-wrap:wrap;margin-bottom:1.4rem}}h1{{font-size:2.1rem;margin:0}}
a{{color:#115f4a;margin-right:1rem}}dl{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));
gap:1rem;margin:0 0 1.4rem}}dl div,section{{border:1px solid #cfded8;border-radius:.55rem;background:white;
padding:1rem}}dt{{color:#425c55}}dd{{font-size:1.55rem;margin:.3rem 0 0;font-weight:650}}section{{margin-top:1rem;
overflow:auto}}h2{{margin-top:0;font-size:1.25rem}}table{{width:100%;border-collapse:collapse}}
th,td{{text-align:left;padding:.55rem;border-bottom:1px solid #e3eeea;white-space:nowrap}}
</style></head><body><main><header><h1>Vett AgenticOps</h1>
<nav aria-label="Observability"><a href="/drift">Drift report</a><a href="/metrics">Prometheus metrics</a></nav>
</header><dl>{tiles}</dl>{runs}{agents}{tools}</main></body></html>"""


def create_app(store: Traces | None = None, downstream: httpx.Client | None = None,
               snapshot_path: Path = SNAPSHOT) -> FastAPI:
    store = store or Traces()
    http = downstream or httpx.Client(trust_env=False)

    def kb_url() -> str:
        return os.getenv("KB_URL", "").rstrip("/")

    async def repair_exports() -> None:
        while True:
            try:
                await asyncio.to_thread(store.repair)
            except (psycopg.Error, OSError):
                LOG.warning("Trace projection repair will retry", exc_info=True)
            await asyncio.sleep(15)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if key("AGENTOPS_TOKEN") == key("AGENTOPS_OPERATOR_TOKEN"):
            raise RuntimeError("Use separate AgenticOps ingestion and operator credentials")
        await asyncio.to_thread(store.migrate)
        worker = asyncio.create_task(repair_exports())
        try:
            yield
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            if downstream is None:
                http.close()

    app = FastAPI(title="Vett AgenticOps", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        from tempfile import TemporaryFile

        try:
            with store.connect() as db:
                db.execute("SELECT run_id FROM trace_exports LIMIT 1")
            store.directory.mkdir(parents=True, exist_ok=True)
            with TemporaryFile(dir=store.directory):
                pass
            http.get(kb_url() + "/health", timeout=3).raise_for_status()
        except (psycopg.Error, OSError, httpx.HTTPError) as exc:
            raise HTTPException(503, "AgenticOps dependencies are unavailable") from exc
        return {"status": "ready"}

    @app.post("/trace", dependencies=[Depends(writer)])
    def trace(record: TraceRecord) -> dict[str, bool]:
        try:
            UUID(record.run_id)
            if not STEP.fullmatch(record.step_id):
                raise ValueError("Invalid step identifier")
            inserted = store.ingest(record)
        except ValueError as exc:
            raise HTTPException(422, "Invalid trace identifiers") from exc
        except (psycopg.Error, OSError) as exc:
            raise HTTPException(503, "Trace persistence is temporarily unavailable") from exc
        return {"inserted": inserted}

    def records(run_id: UUID) -> list[TraceRecord]:
        found = store.list(run_id)
        if not found:
            raise HTTPException(404, "Trace not found")
        return found

    @app.get("/runs/{run_id}/trace", dependencies=[Depends(operator)])
    def read(run_id: UUID) -> list[TraceRecord]:
        return records(run_id)

    @app.post("/replay/{run_id}", dependencies=[Depends(operator)])
    def replay_run(run_id: UUID) -> dict[str, Any]:
        return replay(records(run_id))

    @app.get("/drift", dependencies=[Depends(operator)])
    def drift_report() -> dict[str, Any]:
        return drift(store, kb_url(), http, snapshot_path)

    @app.get("/metrics", dependencies=[Depends(operator)], response_class=PlainTextResponse)
    def metrics() -> PlainTextResponse:
        return PlainTextResponse(prometheus(report(store)), media_type="text/plain; version=0.0.4")

    @app.get("/dashboard", dependencies=[Depends(operator)], response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        return HTMLResponse(page(report(store)), headers={"Cache-Control": "no-store"})

    return app


app = create_app()
