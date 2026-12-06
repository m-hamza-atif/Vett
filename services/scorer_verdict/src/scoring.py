import json
import os
from pathlib import Path

import httpx
from yaml import safe_load

from schemas import DimensionScore
from schemas.passages import relevant_passage
from schemas.scoring import DIMENSIONS, ScoreDraft, ScoreRequest
from schemas.usage import capture, usage

ROOT = Path(__file__).resolve().parents[3]


def load_rubric(directory: Path) -> dict:
    manifest = safe_load((directory / "v1.yaml").read_text(encoding="utf-8"))
    if set(manifest["dimensions"]) != set(DIMENSIONS):
        raise ValueError("The rubric must define all six dimensions")
    dimensions = {}
    for name, filename in manifest["dimensions"].items():
        record = safe_load((directory / filename).read_text(encoding="utf-8"))
        examples = {example["expected"]["score"] for example in record["worked_examples"]}
        if (record["dimension"] != name or record["version"] != manifest["version"]
                or set(record["anchors"]) != set(range(6)) or examples != set(range(6))):
            raise ValueError(f"Invalid rubric dimension: {name}")
        dimensions[name] = record
    return {"version": manifest["version"], "dimensions": dimensions}


RUBRIC = load_rubric(ROOT / "rubrics")
SYSTEM = (ROOT / "prompts/scoring_v1.txt").read_text(encoding="utf-8")


class ScorerAbstained(ValueError):
    pass


def scoring_messages(request: ScoreRequest) -> list[dict[str, str]]:
    data = request.model_dump(mode="json")
    data["idea"] = data["idea"][:1200]
    data["evidence"] = [
        {"evidence_id": item.evidence_id,
         "quote": relevant_passage(item.quote, request.idea[:1200] + " " + request.dimension, 350),
         "source": item.source}
        for item in request.evidence[:8]
    ]
    data["profile"]["skills"] = [value[:100] for value in data["profile"]["skills"][:10]]
    data["profile"]["interests"] = [value[:100] for value in data["profile"]["interests"][:6]]
    data["anchors"] = RUBRIC["dimensions"][request.dimension]["anchors"]
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]


def checked_draft(raw: str, request: ScoreRequest) -> ScoreDraft:
    draft = ScoreDraft.model_validate_json(raw, strict=True)
    if set(draft.evidence_ids) - {item.evidence_id for item in request.evidence[:8]}:
        raise ValueError("Scorer referenced evidence outside the request")
    return draft


def local_chat(messages: list[dict[str, str]], schema: dict, *, model: str | None = None) -> str:
    base = os.environ["OLLAMA_BASE_URL"].rstrip("/")
    actual_model = model or os.getenv("OLLAMA_MODEL") or "llama3.2:3b"
    with httpx.Client(timeout=180, trust_env=False) as client:
        response = client.post(f"{base}/api/chat", json={
            "model": actual_model,
            "messages": messages, "stream": False, "format": schema,
            "options": {"temperature": 0, "num_predict": 1100, "num_ctx": 4096},
        })
        response.raise_for_status()
        body = response.json()
        capture(body.get("prompt_eval_count", 0), body.get("eval_count", 0), model=actual_model)
        return body["message"]["content"]


def hosted_chat(messages: list[dict[str, str]]) -> str:
    base = os.environ["SCOUTS_URL"].rstrip("/")
    with httpx.Client(timeout=70, trust_env=False) as client:
        response = client.post(f"{base}/model/score", json={"messages": messages})
        response.raise_for_status()
        body = response.json()
        capture(body["tokens_in"], body["tokens_out"], body["cost_usd"], "openai/gpt-oss-20b")
        return body["content"]


def score(request: ScoreRequest) -> DimensionScore:
    messages = scoring_messages(request)
    draft = None
    model = os.getenv("OLLAMA_MODEL") or "llama3.2:3b"
    for attempt in range(2):
        try:
            raw = local_chat(messages, ScoreDraft.model_json_schema(), model=model)
            draft = checked_draft(raw, request)
            break
        except (httpx.HTTPError, ValueError, KeyError):
            if attempt == 0:
                observed = usage.get()
                if observed is not None:
                    observed.retries += 1
                messages = messages + [{"role": "user", "content": "Return only valid JSON and cite the supplied evidence IDs."}]
    if draft is None:
        model = "openai/gpt-oss-20b"
        draft = checked_draft(hosted_chat(messages), request)
    if draft.score is None:
        raise ScorerAbstained(draft.reason)
    return DimensionScore(**draft.model_dump(), dimension=request.dimension, features=request.features,
                          rubric_version=RUBRIC["version"], model=model)
