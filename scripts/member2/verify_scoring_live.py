"""Collect one bounded set of live scoring and discovery evidence using existing Compose data."""

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any
from uuid import UUID

from schemas import EvidenceItem, VerdictResult
from schemas.passages import relevant_passage
from schemas.scoring import DIMENSIONS, ScoreRequest
from scripts.member2.verify_phase2 import Smoke, write

ARTIFACTS = Path(".artifacts/member2")
ORIGINAL = ARTIFACTS / "results/phase2-verify-4a420599/score-requests-original.jsonl"
IDEA = (
    "Build a local CSV reconciliation and workbook error-checking prototype for private-credit operations analysts. "
    "Compare loan servicing and fund accounting exports to flag unmatched balances and duplicate transactions. "
    "Two students will build a Python CLI and automated tests for CSV parsing and reconciliation in six weeks. "
    "Use only synthetic CSV files, with no accounts, cloud uploads, or live borrower records."
)
NICHE = "manual conference attendee follow-up using event notes, email and spreadsheets"
SECOND_IDEA = (
    "Build a local conference attendee follow-up tool for B2B event teams who manually search notes and spreadsheets "
    "for people to contact. Reconcile two synthetic CSV exports and show unmatched records and follow-up statuses. "
    "Implement a Python CLI and test suite in six weeks. Use no live contacts, email sending or cloud upload."
)


def in_container(service: str, *argv: str, payload: str = "") -> str:
    result = subprocess.run(["docker", "compose", "--profile", "integration", "exec", "-T", service, *argv],
                            input=payload, capture_output=True, text=True, encoding="utf-8", check=True)
    return result.stdout.strip()


def diagnose(path: Path) -> None:
    records = [json.loads(line) for line in ORIGINAL.read_text(encoding="utf-8").splitlines()]
    for row in records:
        ScoreRequest.model_validate(row["input"])
    selected = next(row for row in records if row["input"]["dimension"] == "demand_pain")
    # The endpoint in the already running scorer receives the original recorded request unchanged.
    code = """
import json, os, sys
import httpx
response = httpx.post(os.environ['SCORER_VERDICT_URL'] + '/score', json=json.load(sys.stdin),
                      timeout=420, trust_env=False)
print(json.dumps({'http_status': response.status_code, 'body': response.json(),
                  'usage': {k: v for k, v in response.headers.items() if k.startswith('x-vett-')}}))
"""
    response = in_container("agents-orch", "python", "-c", code, payload=json.dumps(selected["input"]))
    write(path / "original-score-probe.json", {"validated_recorded_requests": len(records),
                                               "run_id": selected["run_id"], "step_id": selected["step_id"],
                                               "dimension": selected["input"]["dimension"], "response": json.loads(response)})


def fully_scored(run: dict[str, Any]) -> list[tuple[VerdictResult, list[EvidenceItem]]]:
    found = []
    for row in run["verdicts"]:
        verdict = VerdictResult.model_validate(row)
        evidence = [EvidenceItem.model_validate(item) for item in run["evidence_by_idea"][verdict.idea_id]]
        ids = {item.evidence_id for item in evidence}
        if {score.dimension for score in verdict.scores} == set(DIMENSIONS) and all(
            score.evidence_ids and set(score.evidence_ids) <= ids for score in verdict.scores
        ):
            found.append((verdict, evidence))
    return found


class ScoringSmoke(Smoke):
    def prepare(self) -> None:
        profile = self.api("GET", "/profile")
        self.record("profile", self.api("PUT", "/profile", json={
            **profile, "skills": ["Python", "SQL", "testing", "data cleaning"],
            "interests": ["spreadsheet reconciliation", "conference operations"],
            "hours_per_week": 8, "weeks_available": 6, "team_size": 2,
        }))

    def run_and_trace(self, name: str, route: str, body: dict[str, Any]) -> dict[str, Any]:
        result = self.run(name, route, body)
        self.record(name + "-trace", self.operations("GET", f"/runs/{result['run_id']}/trace"))
        return result

    def scored_validate(self) -> None:
        profile = json.loads((self.directory / "profile.json").read_text(encoding="utf-8"))
        user = UUID(profile["user_id"])
        revision = int(in_container("postgres", "psql", "-XqAt", "-U", "vett", "-d", "vett", "-c",
                                    f"SELECT version FROM profiles WHERE user_id='{user}'"))
        # Warm exactly the same cache key that the next real Validate will use. Record its hit in the live trace.
        if "validate" not in self.state:
            code = """
import json, sys
from schemas.workflows import WorkflowRequest
from services.agents_orch.src.client import Services
request = WorkflowRequest.model_validate_json(sys.stdin.read())
services = Services()
items = services.search_for(request.idea, request)
print(json.dumps({'evidence_ids': [item.evidence_id for item in items], 'profile_version': request.profile_version}))
services.http.close()
"""
            data = {"profile": profile, "profile_version": revision, "idea": IDEA}
            primed = in_container("agents-orch", "python", "-c", code, payload=json.dumps(data))
            self.record("retrieval-prime", json.loads(primed))
        self.run_and_trace("validate", "/validate", {"idea": IDEA})

    def supported_discover(self) -> None:
        self.run_and_trace("discover", "/discover", {"niche": NICHE})

    def result(self, name: str) -> dict[str, Any]:
        file = self.directory / (name + ".json")
        return json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}

    def compare_challenge(self) -> None:
        candidates = [found for name in ("validate", "discover") if (run := self.result(name)).get("status") == "complete"
                      for found in fully_scored(run)]
        if len(candidates) == 1:
            second = self.run_and_trace("second", "/validate", {"idea": SECOND_IDEA})
            candidates.extend(fully_scored(second))
        if len(candidates) >= 2:
            ids = [verdict.idea_id for verdict, _ in candidates[:2]]
            compared = self.api("GET", "/ideas/compare", params={"ids": ",".join(ids)})
            assert [item["verdict_result"]["idea_id"] for item in compared] == ids
            assert all({score["dimension"] for score in item["verdict_result"]["scores"]} == set(DIMENSIONS)
                       for item in compared)
            self.record("comparison", {"status": "PASS", "ideas": compared})
        else:
            self.record("comparison", {"status": "NOT RUN", "reason": "Fewer than two fully scored ideas"})
        if (self.directory / "challenge.json").is_file():
            return
        attempted = False
        for verdict, evidence in candidates:
            # Use an excerpt describing an actual competitor's overlapping capabilities, if retrieval supplied one.
            match = next((item for item in evidence if re.search(
                r"error.checks? workbooks|reconcil\w+ (?:accounts|spreadsheets|financial records)|follow-up connected",
                item.quote, re.I)), None)
            if match is None:
                continue
            excerpt = relevant_passage(
                match.quote, "reconcile financial records accounts spreadsheets workbooks attendee follow-up connected", 350
            )
            challenge = {
                "run_id": verdict.run_id,
                "dimension": "competition",
                "claim": f"The competition score understates an existing product's overlap with the proposed workflow. "
                         f"The source describes the overlap here: {excerpt}",
            }
            after = self.api("POST", f"/ideas/{verdict.idea_id}/challenge", json=challenge, timeout=435)
            attempted = True
            passed = after["version"] == verdict.version + 1
            self.record("challenge", {"status": "PASS" if passed else "NO ADVANCE",
                                      "evidence_id": match.evidence_id, "before_version": verdict.version,
                                      "returned": after})
            if passed:
                return
        if not attempted:
            self.record("challenge", {"status": "NOT RUN", "reason": "No fully scored idea with a matching excerpt "
                                                                               "supporting a specific challenge"})

    def acceptance(self) -> int:
        validation = [self.result(name) for name in ("validate", "second")]
        completed = [run for run in validation if run.get("status") == "complete"]
        discover = self.result("discover")
        statuses = {}
        for name in ("validate", "discover", "second"):
            trace = self.directory / f"{name}-trace.json"
            if trace.is_file():
                calls = json.loads(trace.read_text(encoding="utf-8"))
                statuses[name] = [row["output"] for row in calls if row["tool"] == "score" and row["error"]]
        trace = self.directory / "validate-trace.json"
        search = json.loads(trace.read_text(encoding="utf-8")) if trace.is_file() else []
        result = {"validate_six_scores": any(fully_scored(run) for run in completed),
                  "discover_proposals": len(discover.get("proposals", [])),
                  "comparison": self.result("comparison").get("status", "NOT RUN"),
                  "challenge": self.result("challenge").get("status", "NOT RUN"),
                  "live_retrieval_cache_hit": any(row["tool"] == "search" and row["cache_hit"] for row in search),
                  "scorer_failures": statuses}
        self.record("acceptance", result)
        return 0 if (result["validate_six_scores"] and result["discover_proposals"] and result["challenge"] == "PASS"
                     and result["comparison"] == "PASS" and result["live_retrieval_cache_hit"]) else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("diagnose", "prepare", "scored_validate", "supported_discover",
                                          "compare_challenge", "acceptance"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.stage == "diagnose":
        diagnose(args.output)
        return 0
    smoke = ScoringSmoke(args.output)
    try:
        if args.stage != "acceptance":
            smoke.login()
        return getattr(smoke, args.stage)() or 0
    finally:
        smoke.client.close()


if __name__ == "__main__":
    raise SystemExit(main())
