"""Run resumable Phase 2 Compose probes against the real local stack."""
import argparse
import hashlib
import hmac
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from services.ui.src.gateway import parse_events

SNAPSHOT_COUNTS = {"hn": 120, "github": 304, "yc": 1350}
EMBED_DIGEST = "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"


def dotenv() -> dict[str, str]:
    # Read only local settings used by this runner. Child service environments come from Compose.
    names = {"JWT_SECRET", "AGENTOPS_OPERATOR_TOKEN", "VETT_GATEWAY_PORT", "VETT_AGENTOPS_PORT",
             "VETT_UI_PORT", "VETT_SCOUTS_PORT", "VETT_POSTGRES_DSN"}
    fields = {}
    for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
        name, _, value = line.partition("=")
        if name.strip() in names:
            fields[name.strip()] = value.strip().strip("'\"")
    return {name: os.getenv(name, fields.get(name, "")) for name in names}


def write(path: Path, value: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def compose(*args: str) -> str:
    return subprocess.run(["docker", "compose", "--profile", "integration", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


class Smoke:
    def __init__(self, directory: Path, workflow_timeout: int = 7200) -> None:
        self.directory = directory
        self.workflow_timeout = workflow_timeout
        self.directory.mkdir(parents=True, exist_ok=True)
        self.state_path = directory / "checkpoint.json"
        self.state: dict[str, Any] = (json.loads(self.state_path.read_text(encoding="utf-8"))
                                      if self.state_path.exists() else {"account": uuid4().hex})
        self.settings = dotenv()
        self.client = httpx.Client(timeout=httpx.Timeout(25, connect=5), trust_env=False)
        self.gateway = self.local("GATEWAY", 8012)
        self.ops = self.local("AGENTOPS", 8013)
        self.ui = self.local("UI", 8501)
        self.scouts = self.local("SCOUTS", 8010)

    def local(self, name: str, default: int) -> str:
        return f"http://127.0.0.1:{self.settings.get(f'VETT_{name}_PORT') or default}"

    def record(self, name: str, value: Any) -> None:
        write(self.directory / (name + ".json"), value)

    def checkpoint(self) -> None:
        write(self.state_path, self.state)

    def request(self, method: str, url: str, **kwargs: Any) -> Any:
        response = self.client.request(method, url, **kwargs)
        response.raise_for_status()
        return response.json()

    def api(self, method: str, path: str, **kwargs: Any) -> Any:
        return self.request(method, self.gateway + path, headers=self.auth, **kwargs)

    def operations(self, method: str, path: str) -> Any:
        return self.request(method, self.ops + path, headers=self.operator, timeout=80)

    def model(self) -> None:
        url = os.getenv("VETT_HOST_OLLAMA_URL", "http://127.0.0.1:11434")
        version = self.request("GET", url + "/api/version")["version"]
        if version != "0.32.4":
            raise RuntimeError(f"Local verification expects Ollama 0.32.4, got {version}")
        installed = {item["name"]: item["digest"] for item in self.request("GET", url + "/api/tags")["models"]}
        if installed.get("nomic-embed-text:latest") != EMBED_DIGEST:
            raise RuntimeError("The existing embedding model digest did not match the verified runtime")
        model = "llama3.2:3b"
        if model not in installed:
            print(f"Provisioning missing local model {model}.", flush=True)
            pulled = self.request("POST", url + "/api/pull", json={"model": model, "stream": False}, timeout=2400)
            if pulled.get("status") != "success":
                raise RuntimeError("Ollama did not confirm the missing generation model download")
            installed = {item["name"]: item["digest"] for item in self.request("GET", url + "/api/tags")["models"]}
        self.record("ollama", {"version": version, "models": {key: installed[key] for key in
                                                             ("nomic-embed-text:latest", model)}})

    def ready(self) -> None:
        evidence = {}
        for name, base in (("ui", self.ui), ("gateway", self.gateway), ("agentops", self.ops),
                           ("scouts", self.scouts)):
            for route in ("health", "ready"):
                with httpx.Client(timeout=4, trust_env=False) as http:
                    response = http.get(f"{base}/{route}")
                    response.raise_for_status()
                evidence[f"{name}/{route}"] = response.json()
        self.record("health", evidence)

    def seed(self) -> None:
        def coverage() -> dict:
            return json.loads(compose("exec", "-T", "kb-analyst", "python", "-c",
                                      "from urllib.request import urlopen; "
                                      "print(urlopen('http://127.0.0.1:8000/coverage',timeout=15).read().decode())"))

        before = coverage()
        if not before["cards"]:
            self.request("POST", self.scouts + "/ingest", json={"offline": True}, timeout=2400)
        after = coverage()
        self.record("coverage", {"before": before, "after": after, "reused": bool(before["cards"])})
        if after["cards"] != 1774 or sorted(after["by_source"].values()) != sorted(SNAPSHOT_COUNTS.values()):
            raise RuntimeError("The running index does not have the expected bundled snapshot coverage")

    def login(self) -> None:
        identity = self.state["account"]
        synthetic_password = hmac.new(self.settings["JWT_SECRET"].encode(), identity.encode(), hashlib.sha256).hexdigest()
        body = {"email": f"phase2-{identity}@example.test", "password": synthetic_password}
        if not self.state.get("registered"):
            response = self.client.post(self.gateway + "/auth/register", json=body)
            if response.status_code != 409:
                response.raise_for_status()
            self.state["registered"] = True
            self.checkpoint()
        token = self.request("POST", self.gateway + "/auth/login", json=body)["access_token"]
        self.auth = {"Authorization": "Bearer " + token}
        self.operator = {"Authorization": "Bearer " + self.settings["AGENTOPS_OPERATOR_TOKEN"]}

    def profile(self) -> None:
        old = self.api("GET", "/profile")
        update = {**old, "skills": ["Python", "SQL"], "interests": ["campus scheduling"], "hours_per_week": 10}
        fresh = self.api("PUT", "/profile", json=update)
        assert fresh == self.api("GET", "/profile")
        self.record("profile", fresh)

    def run(self, name: str, route: str, data: dict) -> dict[str, Any]:
        run_id = self.state.get(name)
        if run_id is None:
            run_id = self.api("POST", route, json=data)["run_id"]
            self.state[name] = run_id
            self.checkpoint()
        event_path = self.directory / (name + "-events.jsonl")
        recorded = [json.loads(line) for line in event_path.read_text(encoding="utf-8").splitlines()] \
            if event_path.is_file() else []
        offset = recorded[-1]["id"] if recorded else 0
        deadline = time.monotonic() + self.workflow_timeout
        terminal = {"needs_answer", "needs_approval", "complete", "failed"}
        while time.monotonic() < deadline:
            try:
                with self.client.stream("GET", self.gateway + f"/runs/{run_id}/events",
                                        params={"after": offset}, headers={**self.auth, "Last-Event-ID": str(offset)}) \
                        as response:
                    response.raise_for_status()
                    with event_path.open("a", encoding="utf-8") as events:
                        for seq, event in parse_events(response.iter_lines(), offset):
                            offset = seq
                            row = {"id": seq, "event": event}
                            recorded.append(row)
                            events.write(json.dumps(row, ensure_ascii=False) + "\n")
                            events.flush()
                            if event.get("event") in terminal:
                                break
                status = self.api("GET", f"/runs/{run_id}")
            except (httpx.TimeoutException, httpx.RemoteProtocolError):
                continue
            stage = status["status"]
            if stage in {"complete", "failed"}:
                self.record(name, status)
                if stage == "failed":
                    raise RuntimeError(f"{name} failed with {status['error']}")
                if not any(item["event"].get("event") == "step" for item in recorded):
                    raise RuntimeError(f"{name} completed without visible agent progress")
                return status
            if stage == "needs_answer":
                self.api("POST", f"/runs/{run_id}/answer",
                         json={"answer": "Student clubs need one place to find and reserve accessible campus rooms."})
            elif stage == "needs_approval":
                self.api("POST", f"/runs/{run_id}/approve", json={"approve": True})
        raise RuntimeError(f"{name} timed out")

    def validate(self) -> None:
        result = self.run("validate", "/validate", {"idea": "Calendar"})
        assert len(result["verdicts"]) == 1

    def discover(self) -> None:
        self.run("discover", "/discover", {"niche": "developer team tools"})

    def challenge(self) -> None:
        result = json.loads((self.directory / "validate.json").read_text(encoding="utf-8"))
        verdict = result["verdicts"][0]
        if not (self.directory / "challenge.json").exists():
            payload = {"run_id": verdict["run_id"], "dimension": "competition",
                       "claim": "Existing general calendars fully solve accessible campus room reservations."}
            refreshed = self.api("POST", f"/ideas/{verdict['idea_id']}/challenge", json=payload, timeout=430)
            self.record("challenge", refreshed)

    def whatif(self) -> None:
        result = json.loads((self.directory / "validate.json").read_text(encoding="utf-8"))
        idea = result["verdicts"][0]["idea_id"]
        changed = self.run("whatif", f"/ideas/{idea}/whatif",
                           {"change": "Focus on accessible rooms and university single sign-on."})
        assert changed["verdicts"][0]["idea_id"] == idea and changed["verdicts"][0]["version"] > 1

    def history(self) -> None:
        ideas = self.api("GET", "/ideas")
        if len(ideas) < 2:
            self.run("second", "/validate",
                     {"idea": "A read-only backup and recovery checklist for maintainers of student organization websites"})
            ideas = self.api("GET", "/ideas")
        selected = [item["idea_id"] for item in ideas[:2]]
        compare = self.api("GET", "/ideas/compare", params={"ids": ",".join(selected)})
        assert [item["verdict_result"]["idea_id"] for item in compare] == selected
        versions = self.api("GET", f"/ideas/{selected[0]}/versions")
        cached = self.api("GET", f"/ideas/{selected[0]}/versions")
        assert versions and all(item["cache_hit"] for item in cached)
        self.record("history", {"ideas": ideas, "compare": compare, "versions": cached})

    def observe(self) -> None:
        run = self.state["validate"]
        trace = self.operations("GET", f"/runs/{run}/trace")
        result = self.operations("POST", f"/replay/{run}")
        self.record("trace", trace)
        self.record("replay", result)
        self.record("drift", self.operations("GET", "/drift"))
        dashboard = self.client.get(self.ops + "/dashboard", headers=self.operator)
        dashboard.raise_for_status()
        assert "Agent activity" in dashboard.text
        (self.directory / "dashboard.html").write_text(dashboard.text, encoding="utf-8")
        metrics = self.client.get(self.ops + "/metrics", headers=self.operator)
        metrics.raise_for_status()
        (self.directory / "metrics.prom").write_text(metrics.text, encoding="utf-8")
        assert trace and result["status"] == "reproduced", result.get("issues")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["model", "ready", "seed", "profile", "validate",
                                         "discover", "challenge", "whatif", "history", "observe"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    probe = Smoke(args.output)
    if args.stage not in {"model", "ready", "seed"}:
        probe.login()
    try:
        getattr(probe, args.stage)()
    finally:
        probe.client.close()


if __name__ == "__main__":
    main()
