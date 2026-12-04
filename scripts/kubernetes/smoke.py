"""Verify real Vett behavior through the same ingress used by operators."""

import argparse
import base64
import hashlib
import http.client
import json
import secrets
import time
from pathlib import Path
from typing import NotRequired, TypedDict
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from scripts.kubernetes.common import now, write_json


class SmokeEvent(TypedDict):
    id: int
    received_at: str
    event: dict[str, object]


class SmokeEvidence(TypedDict):
    started_at: str
    base: str
    checks: dict[str, int | bool | str]
    events: list[SmokeEvent]
    run_id: NotRequired[str]
    verdicts: NotRequired[list[dict[str, object]]]
    completed_at: NotRequired[str]


def wait_gateway(base: str, timeout: int = 60) -> None:
    deadline = time.monotonic() + timeout
    with httpx.Client(timeout=5, trust_env=False) as client:
        while time.monotonic() < deadline:
            try:
                client.get(base + "/api/ready").raise_for_status()
                return
            except httpx.HTTPError:
                time.sleep(2)
    raise RuntimeError("The ingress did not converge on a ready gateway")


def websocket(url: str) -> None:
    target = urlsplit(url)
    host = target.hostname
    if host is None:
        raise ValueError("The ingress URL must include a hostname")
    connection = http.client.HTTPConnection(host, target.port, timeout=8)
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    try:
        connection.request("GET", "/_stcore/stream", headers={
            "Connection": "Upgrade", "Upgrade": "websocket", "Sec-WebSocket-Version": "13",
            "Sec-WebSocket-Key": key, "Sec-WebSocket-Protocol": "streamlit",
            "Origin": url,
        })
        response = connection.getresponse()
        expected = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if response.status != 101 or response.getheader("Sec-WebSocket-Accept") != expected:
            raise RuntimeError(f"Streamlit WebSocket upgrade returned HTTP {response.status}")
    finally:
        connection.close()


def smoke(base: str, output: Path, complete: bool = False) -> SmokeEvidence:
    wait_gateway(base)
    output.parent.mkdir(parents=True, exist_ok=True)
    evidence: SmokeEvidence = {"started_at": now(), "base": base, "checks": {}, "events": []}
    checks = evidence["checks"]
    with httpx.Client(base_url=base, timeout=httpx.Timeout(25, connect=5), trust_env=False) as client:
        for route in ("/", "/health", "/ready", "/api/health", "/api/ready"):
            response = client.get(route)
            response.raise_for_status()
            checks[route] = response.status_code
        websocket(base)
        checks["streamlit_websocket"] = 101
        credentials = {"email": f"delivery-{uuid4().hex}@example.test", "password": secrets.token_hex(24)}
        response = client.post("/api/auth/register", json=credentials)
        response.raise_for_status()
        checks["register"] = response.status_code
        response = client.post("/api/auth/login", json=credentials)
        response.raise_for_status()
        headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        base_profile = client.get("/api/profile", headers=headers)
        base_profile.raise_for_status()
        profile = {**base_profile.json(), "skills": ["Python"], "interests": ["campus scheduling"], "hours_per_week": 10}
        response = client.put("/api/profile", json=profile, headers=headers)
        response.raise_for_status()
        stored = client.get("/api/profile", headers=headers)
        stored.raise_for_status()
        if stored.json() != response.json() or stored.json().get("hours_per_week") != 10:
            raise RuntimeError("Saved profile did not round trip through the gateway")
        checks["profile_round_trip"] = True
        started = client.post("/api/validate", json={"idea": "Calendar"}, headers=headers)
        started.raise_for_status()
        run_id = started.json()["run_id"]
        evidence["run_id"] = run_id
        stream_events(client, headers, evidence, "needs_answer", time.monotonic() + 45, output)
        if complete:
            answer = client.post(f"/api/runs/{run_id}/answer", headers=headers,
                                 json={"answer": "Student clubs must find and reserve accessible campus rooms."})
            answer.raise_for_status()
            stream_events(client, headers, evidence, "complete", time.monotonic() + 1200, output)
        final = client.get(f"/api/runs/{run_id}", headers=headers)
        final.raise_for_status()
        status = final.json()
        checks["validation_state"] = status["status"]
        if complete:
            if status["status"] != "complete" or len(status["verdicts"]) != 1:
                raise RuntimeError(f"Expected one completed verdict for {run_id}")
            evidence["verdicts"] = status["verdicts"]
            history = client.get("/api/ideas", headers=headers)
            history.raise_for_status()
            if status["verdicts"][0]["idea_id"] not in {idea["idea_id"] for idea in history.json()}:
                raise RuntimeError("The completed validation is missing from persisted idea history")
            checks["idea_history"] = True
        elif status["status"] != "needs_answer":
            raise RuntimeError(f"Expected clarification for {run_id}, got {status['status']}")
    evidence["completed_at"] = now()
    write_json(output, evidence)
    print(json.dumps({"run_id": evidence["run_id"], "checks": checks}), flush=True)
    return evidence


def stream_events(client: httpx.Client, auth: dict[str, str], evidence: SmokeEvidence, target: str,
                  deadline: float, output: Path) -> None:
    attempts = 0
    while time.monotonic() < deadline and attempts < 60:
        attempts += 1
        events = evidence["events"]
        offset = events[-1]["id"] if events else 0
        headers = {**auth, "Last-Event-ID": str(offset)}
        try:
            with client.stream("GET", f"/api/runs/{evidence['run_id']}/events", headers=headers) as response:
                response.raise_for_status()
                if not response.headers.get("content-type", "").startswith("text/event-stream"):
                    raise RuntimeError("Ingress did not return an SSE stream")
                event_id = None
                for line in response.iter_lines():
                    if line.startswith("id:"):
                        event_id = int(line.split(":", 1)[1])
                    elif line.startswith("data:") and event_id is not None:
                        event = json.loads(line.split(":", 1)[1])
                        if event_id != offset + 1:
                            raise RuntimeError(f"Expected SSE event {offset + 1}, got {event_id}")
                        offset = event_id
                        events.append({"id": event_id, "received_at": now(), "event": event})
                        write_json(output, evidence)
                        if event["event"] == target:
                            return
                        if event["event"] in {"failed", "complete", "needs_approval"}:
                            raise RuntimeError(f"Workflow stopped before {target}: {event['event']}")
        except (httpx.TimeoutException, httpx.RemoteProtocolError):
            continue
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for SSE event {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("output", type=Path)
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    smoke(args.base.rstrip("/"), args.output, args.complete)


if __name__ == "__main__":
    main()
