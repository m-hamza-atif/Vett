import os
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException

from schemas import EvidenceItem, IdeaCard

from .store import KnowledgeBase, SearchRequest, coverage, niches

app = FastAPI(title="Vett Knowledge Base")


@lru_cache
def store() -> KnowledgeBase:
    return KnowledgeBase(Path(os.environ["CHROMA_PERSIST_DIR"]), os.environ["OLLAMA_BASE_URL"],
                         os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    try:
        store().vectors.count()
        store().embed(["readiness"])
    except Exception as exc:
        raise HTTPException(503, "Knowledge base or embedding service unavailable") from exc
    return {"status": "ready"}


@app.post("/cards/upsert")
def upsert(cards: list[IdeaCard]) -> dict[str, int]:
    return {"upserted": store().upsert(cards)}


@app.post("/search")
def search(request: SearchRequest) -> list[EvidenceItem]:
    return store().search(request)


@app.get("/coverage")
def get_coverage() -> dict[str, object]:
    return coverage(store().cards())


@app.get("/revision")
def get_revision() -> dict[str, str]:
    return {"revision": store().revision()}


@app.get("/niches")
def get_niches() -> list[dict[str, object]]:
    return niches(store().cards())
