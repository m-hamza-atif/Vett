import httpx

from schemas.usage import ModelUsage, usage
from schemas.workflows import WorkflowRequest
from services.agents_orch.src.client import Services
from test_verdict import example


def test_retrieval_cache_is_profile_and_catalog_scoped(phase2_redis, monkeypatch):
    from uuid import uuid4

    monkeypatch.setenv("REDIS_URL", phase2_redis)
    monkeypatch.setenv("KB_URL", "http://test-kb")
    revision = uuid4().hex
    searches = []

    def kb(request):
        if request.url.path == "/revision":
            return httpx.Response(200, json={"revision": revision})
        searches.append(request)
        return httpx.Response(200, json=[item.model_dump(mode="json") for item in example().evidence])

    services = Services()
    services.http.close()
    services.http = httpx.Client(transport=httpx.MockTransport(kb))
    workflow = WorkflowRequest(profile=example().profile)
    assert services.search_for("calendar", workflow)
    observed = ModelUsage()
    token = usage.set(observed)
    try:
        assert services.search_for("calendar", workflow)
        assert observed.cache_hit and len(searches) == 1
    finally:
        usage.reset(token)
    assert services.search_for("calendar", workflow.model_copy(update={"profile_version": 2}))
    assert len(searches) == 2
    revision = uuid4().hex
    assert services.search_for("calendar", workflow)
    assert len(searches) == 3
