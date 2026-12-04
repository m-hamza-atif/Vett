from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from schemas.scoring import ScoreDraft, ScoreRequest
from schemas.workflows import WorkflowRequest
from services.agents_orch.src.client import Services
from services.agents_orch.src.workflow import Run, Workflow
from services.scorer_verdict.src import scoring
from services.scorer_verdict.src.app import app as scorer_app
from test_verdict import example


@pytest.mark.parametrize("invalid_request", [False, True])
def test_score_trace_distinguishes_abstention_from_invalid_request(monkeypatch, tmp_path: Path, invalid_request):
    original = example()
    request = ScoreRequest(idea="Room booking for student clubs", profile=original.profile,
                           dimension="demand_pain", evidence=original.evidence)
    reason = "The supplied excerpts do not establish how frequently the problem occurs."
    invoked = []

    def local_chat(*args, **kwargs):
        invoked.append(True)
        return ScoreDraft(score=None, confidence=0, evidence_ids=[request.evidence[0].evidence_id],
                          reason=reason).model_dump_json()

    monkeypatch.setattr(scoring, "local_chat", local_chat)
    monkeypatch.setattr(scoring, "hosted_chat", lambda _: pytest.fail("Abstention triggered fallback"))
    monkeypatch.setenv("SCORER_VERDICT_URL", "http://scorer")
    services = Services()
    records = []
    monkeypatch.setattr(services, "trace", records.append)
    services.http.close()

    with TestClient(scorer_app) as endpoint:
        def post(_request: httpx.Request) -> httpx.Response:
            payload = request.model_dump(mode="json")
            if invalid_request:
                payload["evidence"] = []
            response = endpoint.post("/score", json=payload)
            assert response.status_code == 422
            return httpx.Response(response.status_code, json=response.json(), headers=response.headers)

        with httpx.Client(transport=httpx.MockTransport(post)) as services.http:
            engine = Workflow(services, tmp_path / "fallback.jsonl")
            run = Run("validate", WorkflowRequest(profile=request.profile, idea=request.idea))
            with pytest.raises(httpx.HTTPStatusError):
                engine.call(run, "Demand and Pain", "score", request.model_dump(mode="json"),
                            lambda: services.score(request), tokens=16000, cost=0.005)

    assert len(records) == 1 and records[0].error == "HTTPStatusError"
    if invalid_request:
        assert not invoked
        assert records[0].output == {"http_status": 422, "status": "request_validation_error",
                                     "fields": [{"loc": ["body", "evidence"], "type": "too_short"}]}
    else:
        assert invoked == [True]
        assert records[0].output == {"http_status": 422, "status": "abstained", "reason": reason}
