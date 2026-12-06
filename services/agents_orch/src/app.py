import asyncio
import json
import os
from pathlib import Path
from threading import RLock
from uuid import UUID

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse

from schemas import VerdictResult
from schemas.workflows import Budget, ChallengeRequest, ResumeRequest, WorkflowRequest
from .client import Services
from .guardrails import safe_input
from .workflow import BudgetExhausted, Run, Workflow

app = FastAPI(title="Vett Agent Orchestrator")
workflow = Workflow(Services(), Path(os.getenv("TRACE_BUFFER_PATH", "data/traces/fallback.jsonl")), record_context=True)
runs: dict[str, Run] = {}
index_lock = RLock()


def retrieve(run_id: str) -> Run:
    with index_lock:
        if run_id not in runs:
            raise HTTPException(404, "Run not found")
        return runs[run_id]


def checked(value: str, run: Run) -> str:
    try:
        return safe_input(value)
    except ValueError as exc:
        workflow.decision(run, f"blocked-{UUID(bytes=os.urandom(16), version=4)}", "input_blocked", {})
        raise HTTPException(422, str(exc)) from exc


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    dependencies = {"KB_URL": "/health", "SCORER_VERDICT_URL": "/health", "OLLAMA_BASE_URL": "/api/version"}
    try:
        with httpx.Client(timeout=1.5, trust_env=False) as client:
            for name, path in dependencies.items():
                client.get(os.environ[name].rstrip("/") + path).raise_for_status()
    except (KeyError, httpx.HTTPError) as exc:
        raise HTTPException(503, "A required workflow dependency is unavailable") from exc
    return {"status": "ready"}


def start(mode: str, request: WorkflowRequest, tasks: BackgroundTasks, run_id: UUID | None = None) -> dict[str, str]:
    run = Run(mode, request) if run_id is None else Run(mode, request, id=str(run_id))
    checked(request.idea, run)
    checked(request.niche, run)
    for interest in request.profile.interests:
        checked(interest, run)
    with index_lock:
        if run.id in runs:
            existing = runs[run.id]
            if existing.mode != mode or existing.request != request:
                raise HTTPException(409, "Run ID already used")
            return {"run_id": run.id}
        runs[run.id] = run
    workflow.emit(run, "queued")
    tasks.add_task(workflow.execute, run)
    return {"run_id": run.id}


@app.post("/workflows/discover", status_code=202)
def discover(request: WorkflowRequest, tasks: BackgroundTasks,
             x_vett_run_id: UUID | None = Header(default=None)) -> dict[str, str]:
    return start("discover", request, tasks, x_vett_run_id)


@app.post("/workflows/validate", status_code=202)
def validate(request: WorkflowRequest, tasks: BackgroundTasks,
             x_vett_run_id: UUID | None = Header(default=None)) -> dict[str, str]:
    return start("validate", request, tasks, x_vett_run_id)


@app.get("/workflows/{run_id}")
def status(run_id: str) -> dict[str, object]:
    run = retrieve(run_id)
    with run.lock:
        return {
            "run_id": run.id, "status": run.stage, "error": run.error,
            "proposals": run.proposals, "verdicts": run.verdicts, "steps": run.steps,
            "evidence_by_idea": {idea_id: item.evidence for idea_id, item in run.validations.items()},
            "reserved_tokens": run.reserved_tokens, "reserved_cost_usd": round(run.reserved_cost, 5),
            "tokens_in": run.tokens_in, "tokens_out": run.tokens_out,
            "cost_usd": round(run.estimated_cost, 8),
        }


@app.get("/workflows/{run_id}/events")
async def events(run_id: str, after: int = 0) -> StreamingResponse:
    run = retrieve(run_id)

    async def stream():
        offset = max(0, after)
        heartbeat = 0
        while True:
            with run.lock:
                batch = run.events[offset:]
                stage = run.stage
            for event in batch:
                offset += 1
                yield f'id: {offset}\nevent: {event["event"]}\ndata: {json.dumps(event)}\n\n'
            if stage in ("needs_answer", "needs_approval", "complete", "failed"):
                return
            heartbeat += 1
            if heartbeat % 40 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/workflows/{run_id}/verdict-input/{idea_id}")
def verdict_input(run_id: str, idea_id: str) -> dict:
    run = retrieve(run_id)
    with run.lock:
        if run.stage != "complete" or idea_id not in run.validations:
            raise HTTPException(404, "Completed verdict input is unavailable")
        return run.validations[idea_id].model_dump(mode="json")


@app.post("/workflows/resume/{run_id}", status_code=202)
def resume(run_id: str, data: ResumeRequest, tasks: BackgroundTasks) -> dict[str, str]:
    run = retrieve(run_id)
    with run.lock:
        if run.stage == "needs_answer" and data.answer:
            answer = checked(data.answer, run)
            if not answer:
                raise HTTPException(422, "Answer cannot be blank")
            run.answer = answer
        elif run.stage == "needs_approval" and data.approve is not None:
            if not data.approve:
                workflow.status(run, "failed", detail="Budget increase declined")
                return {"run_id": run.id}
            suggested = Budget.model_validate(run.events[-1]["requested_budget"])
            run.request = run.request.model_copy(update={"budget": data.budget or suggested})
        else:
            raise HTTPException(409, "Run is not awaiting this response")
        workflow.status(run, "queued")
        tasks.add_task(workflow.execute, run)
    return {"run_id": run.id}


@app.post("/workflows/challenge")
def challenge(request: ChallengeRequest) -> VerdictResult:
    run = retrieve(request.run_id)
    checked(request.claim, run)
    with run.lock:
        if run.stage != "complete" or request.idea_id not in run.validations:
            raise HTTPException(409, "Idea has no completed validation")
        try:
            first = run.steps + 1
            workflow.decision(run, f"challenge-context-{first}", "challenge_context",
                              {"first_step": first, "request": request.model_dump(mode="json")})
            result = workflow.challenge(run, request)
            workflow.decision(run, f"challenge-finished-{first}", "challenge_finished",
                              {"first_step": first, "last_step": run.steps},
                              {"verdict": result.model_dump(mode="json")})
            return result
        except BudgetExhausted as exc:
            workflow.decision(run, f"challenge-finished-{first}", "challenge_finished",
                              {"first_step": first, "last_step": run.steps},
                              {"error": "BudgetExhausted"})
            raise HTTPException(409, "Approved workflow budget exhausted") from exc
