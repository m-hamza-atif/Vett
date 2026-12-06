import json
import re
from collections import defaultdict, deque
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import Any, TypeVar

from pydantic import BaseModel, TypeAdapter, ValidationError

from schemas import DimensionScore, EvidenceItem, TraceRecord, VerdictResult
from schemas.scoring import ScoreRequest, VerdictRequest
from schemas.telemetry import redact
from schemas.workflows import ChallengeRequest, WorkflowRequest
from services.agents_orch.src.client import CRITIC_PROMPTS_HASH, PROMPT, Services
from services.agents_orch.src.workflow import SCORERS, Run, Workflow, serialize
from services.scorer_verdict.src.engine import Rules, decide, load_rules

ROOT = Path(__file__).resolve().parents[3]
Value = TypeVar("Value", bound=BaseModel)
EVIDENCE: TypeAdapter[list[EvidenceItem]] = TypeAdapter(list[EvidenceItem])
NICHES: TypeAdapter[list[dict[str, Any]]] = TypeAdapter(list[dict[str, Any]])
AGENTS = {dimension: agent for agent, dimensions in SCORERS for dimension in dimensions}


class MissingReplayInput(RuntimeError):
    pass


class RecordedServices(Services):
    def __init__(self, records: list[TraceRecord], rules: Rules) -> None:
        # The replay adapter never creates a network client.
        self.rules = rules
        self.calls: dict[tuple[str, str, str], deque[TraceRecord]] = defaultdict(deque)
        self.lock = Lock()
        self.issues: list[str] = []
        self.replayed: list[str] = []
        for record in sorted(records, key=lambda item: int(item.step_id)):
            self.calls[self.key(record.agent, record.tool or "", record.input)].append(record)

    @staticmethod
    def key(agent: str, tool: str, payload: dict) -> tuple[str, str, str]:
        return agent, tool, json.dumps(redact(payload), sort_keys=True, separators=(",", ":"))

    def read(self, agent: str, tool: str, payload: dict) -> Any:
        with self.lock:
            candidates = self.calls.get(self.key(agent, tool, payload))
            if not candidates:
                self.issues.append(f"Missing recorded input/output for {agent}/{tool}")
                raise MissingReplayInput(tool)
            record = candidates.popleft()
            self.replayed.append(record.step_id)
        if record.error is not None:
            kind = record.error if re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,80}", record.error) else "RecordedError"
            raise type(kind, (RuntimeError,), {})("Recorded service failure")
        if record.output is None or "result" not in record.output:
            with self.lock:
                self.issues.append(f"Step {record.step_id} has no recorded result")
            raise MissingReplayInput(record.step_id)
        return record.output["result"]

    def search_for(self, query: str, workflow: WorkflowRequest) -> list[EvidenceItem]:
        return self.search(query)

    def search(self, query: str) -> list[EvidenceItem]:
        return EVIDENCE.validate_python(self.read("Knowledge Base", "search", {"query": query}))

    def niches(self) -> list[dict]:
        return NICHES.validate_python(self.read("Gap Analyst", "niches", {}))

    def model(self, role: str, payload: dict, result_type: type[Value]) -> Value:
        return result_type.model_validate(self.read(role, "ollama", payload))

    def score(self, request: ScoreRequest) -> DimensionScore:
        return DimensionScore.model_validate(self.read(AGENTS[request.dimension], "score", request.model_dump(mode="json")))

    def verdict(self, request: VerdictRequest) -> VerdictResult:
        recorded = VerdictResult.model_validate(self.read("Verdict Engine", "verdict", request.model_dump(mode="json")))
        computed = decide(request, self.rules)
        if redact(computed.model_dump(mode="json")) != recorded.model_dump(mode="json"):
            self.issues.append("The deterministic verdict or its rules version differs from the recording")
        return computed

    def trace(self, record: TraceRecord) -> None:
        pass

    def finish(self, issues: list[str], steps: list[str]) -> None:
        issues.extend(self.issues)
        unused = sorted(int(record.step_id) for calls in self.calls.values() for record in calls)
        if unused:
            issues.append("Unused recorded steps: " + ", ".join(map(str, unused)))
        steps.extend(self.replayed)


def replay(records: list[TraceRecord], rules_path: Path | None = None) -> dict[str, Any]:
    context = next((row for row in records if row.tool == "workflow_context"), None)
    finished = next((row for row in records if row.tool == "workflow_finished"), None)
    if context is None or finished is None or finished.output is None:
        return {"status": "incomplete", "issues": ["Recorded workflow context or terminal outcome is missing"]}
    versions = {
        "debate_prompt_sha256": context.input.get("debate_prompt_sha256"),
        "rubric": context.input.get("rubric_version"),
        "configured_model": context.input.get("ollama_model"),
        "observed_models": sorted({row.model for row in records if row.model}),
        "verdict_versions": [recorded["versions"] for row in records if row.tool == "verdict" and row.output
                             and isinstance(recorded := row.output.get("result"), dict) and "versions" in recorded],
    }
    critic_version = context.input.get("critic_prompt_sha256")
    if critic_version is not None:
        versions["critic_prompt_sha256"] = critic_version
    issues: list[str] = []
    if versions["debate_prompt_sha256"] != sha256(PROMPT.encode()).hexdigest():
        issues.append("Recorded debate prompt differs from this deployment")
    extractive_prompt = "f36504d792b21f31aba445e4b66807280cc28db2e9e27f97fb4213e7da4433d2"
    previous_critic = "e071c897970cfdfb46fd85e671cecfe6ad57f9291d993d338fee2f3d2108e5c9"
    proposal_only_critic = "58da3275f90699c53503399a1dedaee2bbd0a38cea4a616f36ea1869a7c1e700"
    if critic_version not in (None, extractive_prompt, previous_critic, proposal_only_critic, CRITIC_PROMPTS_HASH):
        issues.append("Recorded Critic prompt differs from this deployment")
    steps: list[str] = []
    challenge_results: list[dict] = []
    tables = {int(row.step_id): row for row in records if row.step_id.isascii() and row.step_id.isdecimal()}
    try:
        rules = load_rules(rules_path or ROOT / "config/verdict_rules.yaml")
        mode = context.input["mode"]
        if mode not in ("discover", "validate"):
            raise ValueError("Invalid recorded workflow mode")
        run = Run(str(mode), WorkflowRequest.model_validate(context.input["request"]), id=context.run_id)
        answer = context.input.get("answer")
        run.answer = str(answer) if answer is not None else None

        def replay_segment(first: int, last: int) -> tuple[RecordedServices, Workflow]:
            if not 1 <= first <= 10_001 or not first - 1 <= last <= 10_000:
                raise ValueError("Invalid recorded step bounds")
            missing = set(range(first, last + 1)) - tables.keys()
            if missing:
                issues.append("Missing trace steps: " + ", ".join(map(str, sorted(missing))))
            service = RecordedServices([row for step, row in tables.items() if first <= step <= last], rules)
            return service, Workflow(service, Path("."), legacy_role_payloads=critic_version is None,
                                     replay_extractive_review=critic_version == extractive_prompt,
                                     replay_without_competition_check=critic_version in
                                     (None, extractive_prompt, previous_critic),
                                     replay_proposal_only_check=critic_version == proposal_only_critic)

        end = int(str(finished.input["last_step"]))
        service, workflow = replay_segment(1, end)
        workflow.execute(run)
        actual: dict[str, Any] = {"status": run.stage}
        if run.stage == "complete":
            actual.update(verdicts=serialize(run.verdicts), proposals=serialize(run.proposals))
        elif run.stage == "failed":
            actual["error"] = run.error
        if redact(actual) != finished.output:
            issues.append("Replayed workflow outcome differs from the recorded outcome")
        service.finish(issues, steps)

        challenges = sorted((row for row in records if row.tool == "challenge_context"), key=lambda row: row.ts)
        for challenge in challenges:
            suffix = challenge.step_id.removeprefix("challenge-context-")
            outcome = next((row for row in records if row.step_id == f"challenge-finished-{suffix}"), None)
            if outcome is None or outcome.output is None:
                issues.append(f"Challenge {suffix} has no recorded outcome")
                break
            first = int(str(challenge.input["first_step"]))
            last = int(str(outcome.input["last_step"]))
            service, workflow = replay_segment(first, last)
            try:
                result: dict[str, Any] = {"verdict": workflow.challenge(
                    run, ChallengeRequest.model_validate(challenge.input["request"])).model_dump(mode="json")}
            except Exception as exc:
                result = {"error": type(exc).__name__}
            if redact(result) != outcome.output:
                issues.append(f"Challenge {suffix} differs from its recorded outcome")
            challenge_results.append(result)
            service.finish(issues, steps)
            end = max(end, last)
        if any(step > end for step in tables):
            issues.append("Recording contains steps outside completed workflow segments")
    except (KeyError, ValidationError, TypeError, ValueError, OSError):
        return {"status": "incomplete", "versions": versions,
                "issues": issues + ["Recorded inputs or the local rules configuration could not be decoded"]}
    return {"status": "incomplete" if issues else "reproduced", "run_id": context.run_id,
            "replayed_steps": sorted(steps, key=int), "outcome": actual, "challenges": challenge_results,
            "versions": versions, "issues": sorted(set(issues)),
            "redacted_inputs": any("[REDACTED]" in row.model_dump_json() for row in records),
            "replayed_at": datetime.now(UTC).isoformat()}
