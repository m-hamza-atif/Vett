import json
import os
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, TypeAdapter

from schemas import DimensionScore, EvidenceItem, TraceRecord, VerdictResult
from schemas.scoring import ScoreRequest, VerdictRequest
from schemas.usage import capture, usage
from schemas.workflows import WorkflowRequest

Response = TypeVar("Response", bound=BaseModel)
PROMPT = (Path(__file__).resolve().parents[3] / "prompts/debate_v1.txt").read_text(encoding="utf-8")


class OllamaReply(BaseModel):
    message: dict[str, str]
    prompt_eval_count: int = 0
    eval_count: int = 0
    model: str | None = None


def score_error(response: httpx.Response) -> dict[str, object]:
    failure: dict[str, object] = {"http_status": response.status_code}
    try:
        body = response.json()
    except ValueError:
        return failure
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, dict) and detail.get("status") == "abstained":
        failure["status"] = "abstained"
        if isinstance(reason := detail.get("reason"), str):
            failure["reason"] = reason[:1200]
    elif response.status_code == 422 and isinstance(detail, list):
        failure["status"] = "request_validation_error"
        failure["fields"] = [
            {"loc": item.get("loc"), "type": item.get("type")}
            for item in detail[:20] if isinstance(item, dict)
        ]
    return failure


class Services:
    def __init__(self) -> None:
        self.http = httpx.Client(timeout=40, trust_env=False)

    def endpoint(self, setting: str, path: str) -> str:
        return os.environ[setting].rstrip("/") + path

    def search(self, query: str) -> list[EvidenceItem]:
        return TypeAdapter(list[EvidenceItem]).validate_python(
            self.post("KB_URL", "/search", {"query": query[:2000], "limit": 12})
        )

    def search_for(self, query: str, workflow: WorkflowRequest) -> list[EvidenceItem]:
        from .retrieval_cache import cached_search

        return cached_search(self, query, workflow)

    def niches(self) -> list[dict]:
        response = self.http.get(self.endpoint("KB_URL", "/niches"))
        response.raise_for_status()
        return response.json()

    def post(self, setting: str, path: str, payload: object, *, timeout: float = 40) -> object:
        response = self.http.post(self.endpoint(setting, path), json=payload, timeout=timeout)
        response.raise_for_status()
        return response.json()

    def _narrow_evidence(self, payload: dict) -> dict:
        values = payload.copy()
        if "evidence" in values:
            values["evidence"] = [
                {**item, "quote": item["quote"][:500]} for item in values["evidence"][:8]
            ]
        return values

    def model(self, role: str, payload: dict, result_type: type[Response]) -> Response:
        data = self._narrow_evidence(payload)
        response = self.post("OLLAMA_BASE_URL", "/api/chat", {
            "model": os.getenv("OLLAMA_MODEL") or "llama3.2:3b",
            "messages": [{"role": "system", "content": PROMPT},
                         {"role": "user", "content": json.dumps({"role": role, **data}, ensure_ascii=False)}],
            "format": result_type.model_json_schema(), "stream": False,
            "options": {"temperature": 0, "num_predict": 850, "num_ctx": 4096},
        }, timeout=120)
        parsed = OllamaReply.model_validate(response)
        capture(parsed.prompt_eval_count, parsed.eval_count, model=parsed.model)
        return result_type.model_validate_json(parsed.message["content"], strict=True)

    def score(self, request: ScoreRequest) -> DimensionScore:
        response = self.http.post(self.endpoint("SCORER_VERDICT_URL", "/score"),
                                  json=request.model_dump(mode="json"), timeout=420)
        capture(int(response.headers.get("X-Vett-Tokens-In", 0)),
                int(response.headers.get("X-Vett-Tokens-Out", 0)),
                float(response.headers.get("X-Vett-Cost-USD", 0)), response.headers.get("X-Vett-Model"))
        observed = usage.get()
        if observed is not None:
            observed.retries = int(response.headers.get("X-Vett-Retries", 0))
            if response.is_error:
                observed.downstream_error = score_error(response)
        response.raise_for_status()
        return DimensionScore.model_validate(response.json())

    def verdict(self, request: VerdictRequest) -> VerdictResult:
        return VerdictResult.model_validate(
            self.post("SCORER_VERDICT_URL", "/verdict", request.model_dump(mode="json"))
        )

    def trace(self, record: TraceRecord) -> None:
        token = os.getenv("AGENTOPS_TOKEN", "")
        response = self.http.post(self.endpoint("AGENTOPS_URL", "/trace"),
                                  json=record.model_dump(mode="json"), timeout=2,
                                  headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
