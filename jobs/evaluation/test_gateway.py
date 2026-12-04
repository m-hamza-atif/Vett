import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from redis import Redis

from services.gateway_data.src.app import create_app, default_status
from services.gateway_data.src.cache import Cache
from services.gateway_data.src.security import issue, jwt_secret
from services.gateway_data.src.store import sse
from services.ui.src.gateway import parse_events
from test_verdict import RULES, example
from services.scorer_verdict.src.engine import decide


class Orchestrator:
    def __init__(self):
        self.inputs = {}
        self.statuses = {}
        self.resumes = []
        self.offsets = []
        self.available = True
        self.challenge_advances = True

    def complete(self, run_id):
        mode, body = self.inputs[run_id]
        request = example()
        request = request.model_copy(update={"run_id": run_id, "idea_id": body["idea_id"], "version": body["version"]})
        verdict = decide(request, RULES).model_dump(mode="json")
        self.statuses[run_id] = {
            **default_status(UUID(run_id), "complete"), "verdicts": [verdict],
            "evidence_by_idea": {body["idea_id"]: [value.model_dump(mode="json") for value in request.evidence]},
            "tokens_in": 27, "tokens_out": 14, "cost_usd": 0.002,
        }
        return verdict

    def handle(self, req):
        path = req.url.path.split("/")
        if not self.available:
            return httpx.Response(404)
        if path[-1] == "ready":
            return httpx.Response(200, json={"status": "ready"})
        if path[-1] in ("validate", "discover"):
            run = req.headers["X-Vett-Run-ID"]
            self.inputs[run] = (path[-1], json.loads(req.content))
            self.statuses[run] = default_status(UUID(run), "needs_answer")
            return httpx.Response(202, json={"run_id": run})
        if path[-1] == "challenge":
            data = json.loads(req.content)
            run = data["run_id"]
            prev = self.statuses[run]["verdicts"][0]
            verdict = {**prev, "version": prev["version"] + int(self.challenge_advances)}
            self.statuses[run]["verdicts"][0] = verdict
            return httpx.Response(200, json=verdict)
        if path[-2] == "resume":
            data = json.loads(req.content)
            self.resumes.append((path[-1], data))
            return httpx.Response(202, json={"run_id": path[-1]})
        if path[-1] == "events":
            offset = int(req.url.params["after"])
            self.offsets.append(offset)
            run = path[-2]
            states = [(1, "queued"), (2, "step"), (3, self.statuses[run]["status"])]
            return httpx.Response(200, text="".join(sse(seq, event, {"event": event, "run_id": run})
                                                   for seq, event in states if seq > offset))
        return httpx.Response(200, json=self.statuses[path[-1]])


@pytest.fixture
def gateway(phase2_store, phase2_redis, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "phase2-test-secret-" * 3)
    monkeypatch.setenv("ORCHESTRATOR_URL", "http://orchestrator")
    fake = Orchestrator()
    transport = httpx.MockTransport(fake.handle)
    downstream = httpx.Client(transport=transport)
    streaming = httpx.AsyncClient(transport=transport)
    with TestClient(create_app(phase2_store, Cache(phase2_redis), downstream, streaming,
                               background=False)) as client:
        yield client, fake, phase2_store


def register(client):
    email = f"{uuid4().hex}@example.edu"
    body = {"email": email, "password": "a-student-key"}
    reply = client.post("/auth/register", json=body)
    assert reply.status_code == 201, reply.text
    return body, {"Authorization": "Bearer " + reply.json()["access_token"]}


def test_auth_profile_rate_limit_and_readiness(gateway, monkeypatch):
    client, fake, store = gateway
    body, headers = register(client)
    assert client.post("/auth/login", json=body).status_code == 200
    assert client.post("/auth/login", json={**body, "password": "bad password"}).status_code == 401
    assert client.post("/auth/register", json={"email": "bad", "password": "short"}).status_code == 422
    assert client.get("/profile", headers={"Authorization": "Bearer bad"}).status_code == 401
    profile = client.get("/profile", headers=headers).json()
    assert profile["goal"] == "course_project"
    assert client.put("/profile", headers=headers, json={**profile, "team_size": 0}).status_code == 422
    result = client.put("/profile", headers=headers, json={**profile, "user_id": "ignored", "skills": ["Python"]})
    assert result.json()["user_id"] == profile["user_id"]
    assert store.profile(UUID(profile["user_id"]))[0].skills == ["Python"]
    expired = jwt.encode({"sub": profile["user_id"], "iss": "vett-gateway", "aud": "vett-api",
                          "iat": datetime.now(UTC) - timedelta(hours=2),
                          "exp": datetime.now(UTC) - timedelta(hours=1)}, jwt_secret(), algorithm="HS256")
    assert client.get("/profile", headers={"Authorization": "Bearer " + expired}).status_code == 401
    assert client.get("/ready").status_code == 200
    fake.available = False
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200
    monkeypatch.setenv("VETT_USER_RATE_LIMIT", "1")
    assert client.get("/profile", headers=headers).status_code == 429


def test_forward_resume_sse_history_and_ownership(gateway, monkeypatch, phase2_redis):
    client, fake, store = gateway
    _, owner = register(client)
    _, stranger = register(client)
    profile = client.get("/profile", headers=owner).json()
    assert client.post("/discover", headers=owner, json={"niche": ""}).status_code == 422
    started = client.post("/discover", headers=owner, json={"niche": "student calendars"}).json()["run_id"]
    assert fake.inputs[started][1]["niche"] == "student calendars"
    run = client.post("/validate", headers=owner, json={"idea": "Calendar"}).json()["run_id"]
    assert fake.inputs[run][1]["profile"]["user_id"] == profile["user_id"]
    assert client.get(f"/runs/{run}", headers=stranger).status_code == 404
    assert client.get(f"/runs/{run}/events", headers=stranger).status_code == 404
    assert client.post(f"/runs/{run}/approve", headers=stranger, json={"approve": True}).status_code == 404
    reply = client.get(f"/runs/{run}/events?after=0", headers={**owner, "Last-Event-ID": "1"})
    assert [row[0] for row in parse_events(iter(reply.text.splitlines()))] == [2, 3]
    assert fake.offsets == [1]
    assert client.post(f"/runs/{run}/answer", headers=owner, json={"answer": "For student clubs."}).status_code == 202
    assert client.post(f"/runs/{run}/approve", headers=owner, json={"approve": True}).status_code == 202
    assert fake.resumes == [(run, {"answer": "For student clubs."}), (run, {"approve": True})]
    fake.complete(run)
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: client.get(f"/runs/{run}", headers=owner), range(4)))
    assert all(reply.status_code == 200 and reply.json()["tokens_in"] == 27 for reply in replies)
    idea = replies[0].json()["verdicts"][0]["idea_id"]
    path = f"/ideas/{idea}/versions"
    assert client.get(path, headers=stranger).status_code == 404
    assert client.post(f"/ideas/{idea}/whatif", headers=stranger, json={"change": "Add export"}).status_code == 404
    first = client.get(path, headers=owner).json()
    assert len(first) == 1 and first[0]["evidence"][0]["url"].startswith("https://")
    assert len(first[0]["verdict_result"]["scores"]) == 6 and first[0]["cache_hit"] is False
    assert client.get(path, headers=owner).json()[0]["cache_hit"] is True
    client.put("/profile", headers=owner, json={**profile, "team_size": 2})
    assert client.get(path, headers=owner).json()[0]["cache_hit"] is False
    with store.connect() as db:
        assert db.execute("SELECT count(*) AS n FROM dimension_scores").fetchone()["n"] == 6
        assert db.execute("SELECT count(*) AS n FROM approvals WHERE delivered").fetchone()["n"] == 1
        assert db.execute("SELECT count(*) AS n FROM conversations WHERE delivered").fetchone()["n"] == 1
    fake.available = False
    restart = create_app(store, Cache(phase2_redis), httpx.Client(transport=httpx.MockTransport(fake.handle)),
                         httpx.AsyncClient(transport=httpx.MockTransport(fake.handle)), background=False)
    with TestClient(restart) as recovered:
        assert recovered.get(f"/runs/{run}", headers=owner).json()["status"] == "complete"
        assert recovered.get(path, headers=owner).json()[0]["verdict_result"] == first[0]["verdict_result"]
        resumed = recovered.get(f"/runs/{run}/events?after=3", headers=owner)
        assert resumed.status_code == 200
    with Redis.from_url(phase2_redis) as redis:
        assert any(redis.scan_iter("vett:verdict:*"))


def test_concurrent_whatif_challenge_and_comparison(gateway):
    client, fake, _ = gateway
    _, auth = register(client)
    _, other = register(client)

    def start(headers, idea):
        run = client.post("/validate", headers=headers, json={"idea": idea}).json()["run_id"]
        fake.complete(run)
        return run, client.get(f"/runs/{run}", headers=headers).json()["verdicts"][0]["idea_id"]

    run, idea = start(auth, "Calendar for university clubs")
    _, second = start(auth, "Backups for student organizations")
    foreign_run, foreign = start(other, "Office hours scheduling app")
    assert client.get("/ideas/compare", headers=auth, params={"ids": f"{idea},{foreign}"}).status_code == 404
    challenge = {"run_id": run, "dimension": "risk", "claim": "Challenge the privacy finding."}
    path = f"/ideas/{idea}/challenge"
    assert client.post(path, headers=other, json=challenge).status_code == 404
    assert client.post(path, headers=auth, json={**challenge, "run_id": foreign_run}).status_code == 404
    assert client.post(f"/ideas/{second}/challenge", headers=auth, json=challenge).status_code == 404
    with ThreadPoolExecutor(3) as pool:
        changes = list(pool.map(lambda i: client.post(f"/ideas/{idea}/whatif", headers=auth,
                                                     json={"change": f"Add export option {i}"}), range(3)))
    ids = [change.json()["run_id"] for change in changes]
    assert sorted(fake.inputs[item][1]["version"] for item in ids) == [2, 3, 4]
    assert all(fake.inputs[item][1]["idea_id"] == idea for item in ids)
    changed = client.post(path, headers=auth, json=challenge)
    assert changed.json()["version"] == 5
    fake.challenge_advances = False
    assert client.post(path, headers=auth, json=challenge).json()["version"] == 5
    for item in reversed(ids):
        fake.complete(item)
        assert client.get(f"/runs/{item}", headers=auth).status_code == 200
    versions = client.get(f"/ideas/{idea}/versions", headers=auth).json()
    assert [row["verdict_result"]["version"] for row in versions] == [5, 4, 3, 2, 1]
    compare = client.get("/ideas/compare", headers=auth, params={"ids": f"{second},{idea}"}).json()
    assert [row["verdict_result"]["idea_id"] for row in compare] == [second, idea]


def test_jwt_round_trip_without_infrastructure(monkeypatch):
    from services.gateway_data.src.security import identify, password_hash, verify_password

    monkeypatch.setenv("JWT_SECRET", "separate-test-secret-" * 3)
    user = uuid4()
    assert identify(issue(user)) == user
    assert verify_password("account-password", password_hash("account-password"))
    assert not verify_password("account-password", None)
