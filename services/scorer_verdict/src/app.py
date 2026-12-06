import os
from functools import lru_cache
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Response

from schemas import DimensionScore, VerdictResult
from schemas.scoring import ScoreRequest, VerdictRequest
from schemas.usage import ModelUsage, usage

from .engine import Rules, decide, load_rules
from .scoring import ScorerAbstained, score

app = FastAPI(title="Vett Scorer and Verdict")


@lru_cache
def rules() -> Rules:
    return load_rules(Path(os.getenv("VERDICT_RULES_PATH", "config/verdict_rules.yaml")))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    rules()
    try:
        base = os.environ["OLLAMA_BASE_URL"].rstrip("/")
        with httpx.Client(timeout=3, trust_env=False) as client:
            response = client.get(f"{base}/api/tags")
            response.raise_for_status()
        model = os.getenv("OLLAMA_MODEL") or "llama3.2:3b"
        names = {item["name"] for item in response.json()["models"]}
        if model not in names and f"{model}:latest" not in names:
            raise HTTPException(503, "Configured Ollama model is missing")
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Ollama is unavailable") from exc
    return {"status": "ready"}


@app.post("/score")
def get_score(request: ScoreRequest, response: Response) -> DimensionScore:
    observed = ModelUsage()
    token = usage.set(observed)
    try:
        result = score(request)
        response.headers.update(observed.headers())
        return result
    except ScorerAbstained as exc:
        raise HTTPException(422, {"status": "abstained", "reason": str(exc)},
                            headers=observed.headers()) from exc
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(502, "No scorer returned valid evidence-backed JSON",
                            headers=observed.headers()) from exc
    finally:
        usage.reset(token)


@app.post("/verdict")
@app.post("/whatif")
def verdict(request: VerdictRequest) -> VerdictResult:
    return decide(request, rules())
