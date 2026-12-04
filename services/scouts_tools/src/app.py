import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, HttpUrl

from .hosted import HostedRequest, completion
from .ingest import SNAPSHOT, ingest, push_cards
from .outbound import Outbound

app = FastAPI(title="Vett Scouts")
ingestion_lock = Lock()


@lru_cache
def tool() -> Outbound:
    return Outbound(Path(os.getenv("SCOUTS_CACHE_DIR", "data/http_cache")), os.getenv("GITHUB_TOKEN", ""))


class FetchRequest(BaseModel):
    url: HttpUrl


class IngestRequest(BaseModel):
    offline: bool = False


@app.post("/model/score")
def hosted_score(request: HostedRequest) -> dict[str, str | int | float]:
    try:
        return completion(request, tool())
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            retry = exc.response.headers.get("retry-after", "10")
            raise HTTPException(429, "Hosted scorer rate limit reached", headers={"Retry-After": retry}) from exc
        raise HTTPException(502, "Hosted scorer unavailable") from exc
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(502, "Hosted scorer unavailable") from exc


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    tool()
    try:
        with httpx.Client(timeout=2, trust_env=False) as client:
            client.get(os.environ["KB_URL"].rstrip("/") + "/health").raise_for_status()
    except (KeyError, httpx.HTTPError) as exc:
        raise HTTPException(503, "Knowledge base is unavailable") from exc
    return {"status": "ready"}


@app.post("/fetch")
def fetch(request: FetchRequest) -> dict[str, object]:
    try:
        return {"data": tool().fetch(str(request.url))}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Upstream fetch failed") from exc


@app.post("/ingest")
def run_ingestion(request: IngestRequest) -> dict[str, int]:
    with ingestion_lock:
        try:
            cards = ingest(tool(), Path(os.getenv("CARDS_SNAPSHOT", str(SNAPSHOT))), offline=request.offline)
            push_cards(cards, os.environ["KB_URL"])
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise HTTPException(503, "Ingestion could not complete") from exc
    return {"cards": len(cards), "sources": len({card.source for card in cards})}
