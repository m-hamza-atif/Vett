from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
import os
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Any, TypeVar
from uuid import NAMESPACE_URL, uuid4, uuid5

from pydantic import BaseModel

from schemas import Dimension, DimensionScore, EvidenceItem, TraceRecord, VerdictResult
from schemas.passages import terms
from schemas.scoring import ScoreRequest, VerdictRequest
from schemas.telemetry import redact
from schemas.usage import ModelUsage, usage
from schemas.workflows import Budget, ChallengeRequest, Stage, WorkflowRequest
from .client import CRITIC_PROMPTS_HASH, PROMPT, Services
from .guardrails import Claim, check, safe_evidence
from .models import ChallengeExcerpts, Critique, FeasibilityAssessment, Objection, Objections, Proposal, Proposals

Value = TypeVar("Value")
ModelValue = TypeVar("ModelValue", bound=BaseModel)
SCORERS: tuple[tuple[str, tuple[Dimension, ...]], ...] = (
    ("Demand and Pain", ("demand_pain",)),
    ("Competition and Differentiation", ("competition", "differentiation")),
    ("Feasibility", ("feasibility",)),
    ("Risk and Learning", ("risk", "learning")),
)


class BudgetExhausted(RuntimeError):
    pass


@dataclass
class Run:
    mode: str
    request: WorkflowRequest
    id: str = field(default_factory=lambda: str(uuid4()))
    stage: Stage = "queued"
    events: list[dict[str, Any]] = field(default_factory=list)
    verdicts: list[VerdictResult] = field(default_factory=list)
    proposals: list[Proposal] = field(default_factory=list)
    validations: dict[str, VerdictRequest] = field(default_factory=dict)
    initial_scores: dict[str, list[DimensionScore]] = field(default_factory=dict)
    accepted_objections: dict[str, list[Objection]] = field(default_factory=dict)
    answer: str | None = None
    error: str | None = None
    steps: int = 0
    reserved_tokens: int = 0
    reserved_cost: float = 0
    tokens_in: int = 0
    tokens_out: int = 0
    estimated_cost: float = 0
    lock: Any = field(default_factory=RLock, repr=False)


class Workflow:
    def __init__(self, services: Services, buffer: Path, *, record_context: bool = False,
                 legacy_role_payloads: bool = False, replay_extractive_review: bool = False,
                 replay_without_competition_check: bool = False, replay_proposal_only_check: bool = False) -> None:
        self.services = services
        self.buffer = buffer
        self.record_context = record_context
        self.legacy_role_payloads = legacy_role_payloads
        self.replay_extractive_review = replay_extractive_review
        self.replay_without_competition_check = replay_without_competition_check
        self.replay_proposal_only_check = replay_proposal_only_check
        self.trace_lock = RLock()

    def persist_trace(self, record: TraceRecord) -> None:
        safe_record = TraceRecord.model_validate(redact(record.model_dump(mode="json")))
        try:
            self.services.trace(safe_record)
        except Exception:
            with self.trace_lock:
                self.buffer.parent.mkdir(parents=True, exist_ok=True)
                with self.buffer.open("a", encoding="utf-8") as stream:
                    stream.write(safe_record.model_dump_json() + "\n")

    def decision(self, run: Run, step: str, tool: str, payload: dict, output: dict | None = None) -> None:
        if self.record_context:
            self.persist_trace(TraceRecord(run_id=run.id, step_id=step, agent="Orchestrator", kind="decision",
                                           tool=tool, input=payload, output=output, ts=datetime.now(UTC)))

    def emit(self, run: Run, event: str, **fields: object) -> None:
        with run.lock:
            run.events.append({"event": event, "run_id": run.id, **fields})

    def status(self, run: Run, stage: Stage, **fields: object) -> None:
        with run.lock:
            run.stage = stage
            self.emit(run, stage, **fields)

    def reserve(self, run: Run, tokens: int, cost: float) -> str:
        with run.lock:
            budget = run.request.budget
            if (run.steps + 1 > budget.steps or run.reserved_tokens + tokens > budget.tokens
                    or run.reserved_cost + cost > budget.cost_usd + 1e-9):
                raise BudgetExhausted
            run.steps += 1
            run.reserved_tokens += tokens
            run.reserved_cost += cost
            return str(run.steps)

    def call(self, run: Run, agent: str, tool: str, payload: dict, action: Callable[[], Value],
             *, tokens: int = 0, cost: float = 0) -> Value:
        step = self.reserve(run, tokens, cost)
        self.emit(run, "step", step_id=step, agent=agent, tool=tool, reserved_tokens=run.reserved_tokens,
                  reserved_cost_usd=round(run.reserved_cost, 5))
        started = monotonic()
        error = None
        output: dict[str, object] | None = None
        observed = ModelUsage()
        context = usage.set(observed)
        try:
            result = action()
            output = {"result": serialize(result)}
            return result
        except Exception as exc:
            error = type(exc).__name__
            output = observed.downstream_error
            raise
        finally:
            usage.reset(context)
            with run.lock:
                run.tokens_in += observed.tokens_in
                run.tokens_out += observed.tokens_out
                run.estimated_cost += observed.cost_usd
                self.emit(run, "usage", step_id=step, agent=agent, tokens_in=run.tokens_in,
                          tokens_out=run.tokens_out, cost_usd=round(run.estimated_cost, 8))
            record = TraceRecord(
                run_id=run.id, step_id=step, parent_step=None, agent=agent,
                kind="llm_call" if tokens else "tool_call", tool=tool,
                input=payload, output=output, latency_ms=(monotonic() - started) * 1000,
                tokens_in=observed.tokens_in, tokens_out=observed.tokens_out, cost_usd=observed.cost_usd,
                retries=observed.retries, model=observed.model,
                error=error, cache_hit=observed.cache_hit, ts=datetime.now(UTC),
            )
            self.persist_trace(record)

    def retrieve(self, run: Run, query: str) -> list[EvidenceItem]:
        try:
            scoped_search = getattr(self.services, "search_for", None)
            return safe_evidence(self.call(
                run, "Knowledge Base", "search", {"query": query},
                lambda: scoped_search(query, run.request) if scoped_search else self.services.search(query),
            ))
        except BudgetExhausted:
            raise
        except Exception:
            self.emit(run, "source_unavailable", tool="search")
            return []

    def model(self, run: Run, role: str, payload: dict, result_type: type[ModelValue]) -> ModelValue:
        return self.call(run, role, "ollama", payload,
                         lambda: self.services.model(role, payload, result_type), tokens=5000)

    def review(self, run: Run, idea: str, claim: Claim, evidence: list[EvidenceItem],
               *, gap: bool = False, challenge: ChallengeRequest | None = None) -> bool:
        if not check(claim, evidence):
            return False
        if challenge and challenge.dimension == "competition" and not self.replay_without_competition_check:
            excerpt_terms = terms(claim.quote)
            topic_terms = terms(idea)
            if not self.replay_proposal_only_check:
                # A pasted citation is not an independent description of the challenged feature.
                question = " ".join(challenge.claim.casefold().split())
                excerpt = " ".join(claim.quote.casefold().split())
                topic_terms |= terms(question.replace(excerpt, " "))
                excerpt_terms -= {"benefit", "driven", "growth", "making", "relationship", "scalable", "value"}
            if len(excerpt_terms & topic_terms) < 2:
                return False
        items = [item.model_copy(update={"quote": claim.quote}) for item in evidence
                 if item.evidence_id == claim.evidence_id]
        payload = {"idea": idea, "claim": claim.model_dump(mode="json"), "evidence": serialize(items),
                   "task": "Does the exact quotation substantiate the factual claim? For a gap, verify the existing "
                           "problem or manual workflow described in the claim, not whether the proposed solution works."}
        if self.legacy_role_payloads:
            payload["task"] = "Does the exact quotation substantiate this factual claim about the idea?"
        elif not self.replay_extractive_review:
            payload["review_type"] = "challenge" if challenge else "gap" if gap else "claim"
            if challenge:
                payload.update(dimension=challenge.dimension, challenged_claim=challenge.claim)
        try:
            supported = self.model(run, "Critic", payload, Critique).supported
        except BudgetExhausted:
            raise
        except Exception:
            return False
        # Reproduce historical decisions with their recorded acceptance policy.
        return supported or (self.replay_extractive_review and (gap or challenge is not None)
                             and claim.statement.strip() == claim.quote.strip())

    def discover(self, run: Run) -> list[Proposal]:
        question = run.request.niche or " ".join(run.request.profile.interests) or "student software projects"
        evidence = self.retrieve(run, question)
        if not evidence:
            return []
        trends = self.niches(run)
        shortlist = [{key: niche[key] for key in ("niche", "trend", "cards") if key in niche}
                     for niche in trends if niche.get("gaps")][:6]
        payload = {"niche": question, "profile": serialize(run.request.profile), "niches": shortlist,
                   "task": "Propose a scoped idea that addresses a concrete, quoted problem or manual task. "
                           "The gap statement must describe what is already happening. Cite the exact excerpt "
                           "describing that difficulty, not generic benefits or marketing language.",
                   "evidence": serialize(evidence)}
        if self.legacy_role_payloads:
            payload.pop("task")
        proposals = self.model(run, "Ideator", payload, Proposals).ideas
        proposals = [proposal for proposal in proposals if check(proposal.gap, evidence)]
        for round_number in range(1, 4):
            if not proposals:
                break
            gap_payload = {**payload, "ideas": serialize(proposals), "round": round_number,
                           "task": "Refine the candidates. Preserve exact supporting quotes about the existing "
                                   "manual task or problem. Do not replace those quotes with general benefits."}
            if self.legacy_role_payloads:
                gap_payload["task"] = "Refine candidates using the supplied evidence and retain their supported gaps."
            refined = self.model(run, "Gap Analyst", gap_payload, Proposals).ideas
            proposals = [proposal for proposal in refined if check(proposal.gap, evidence)]
            kept = []
            for proposal in proposals:
                text = f"{proposal.name}: {proposal.description}"
                objections = self.skeptic(run, text, evidence)
                defeat = next((item for item in objections if item.defeats_idea), None)
                if defeat is None or not self.review(run, text, defeat.claim, evidence):
                    kept.append(proposal)
            if len(kept) == len(proposals):
                proposals = kept
                break
            proposals = kept
        return [item for item in proposals[:2]
                if self.review(run, item.description, item.gap, evidence, gap=True)]

    def niches(self, run: Run) -> list[dict]:
        try:
            return self.call(run, "Gap Analyst", "niches", {}, self.services.niches)
        except BudgetExhausted:
            raise
        except Exception:
            return []

    def skeptic(self, run: Run, idea: str, evidence: list[EvidenceItem],
                challenge: ChallengeRequest | None = None) -> list[Objection]:
        payload = {"idea": idea, "evidence": serialize(evidence)}
        if challenge and self.legacy_role_payloads:
            payload["idea"] = idea + "\nChallenge this claim: " + challenge.claim
        elif challenge:
            payload.update(dimension=challenge.dimension, challenged_claim=challenge.claim,
                           task="Test that specific claim and return objections only in the requested dimension. "
                                "Return the shortest exact source excerpt showing the limitation and its evidence ID. "
                                "Return no objections if the evidence does not show a limitation.")
        try:
            if challenge and not self.legacy_role_payloads:
                excerpts = self.model(run, "Skeptic", payload, ChallengeExcerpts).objections
                return [Objection(dimension=challenge.dimension,
                                  claim=Claim(evidence_id=item.evidence_id, quote=item.quote, statement=item.quote))
                        for item in excerpts]
            return self.model(run, "Skeptic", payload, Objections).objections
        except BudgetExhausted:
            raise
        except Exception:
            return []

    def one_scorer(self, run: Run, idea: str, evidence: list[EvidenceItem], agent: str,
                   dimensions: tuple[Dimension, ...], features: dict[str, float]) -> list[DimensionScore]:
        scores = []
        for dimension in dimensions:
            request = ScoreRequest(idea=idea, profile=run.request.profile, dimension=dimension,
                                   evidence=evidence, features=features)
            try:
                score = self.call(run, agent, "score", request.model_dump(mode="json"),
                                  lambda: self.services.score(request), tokens=16000, cost=0.005)
                if score.dimension == dimension and set(score.evidence_ids) <= {item.evidence_id for item in evidence}:
                    scores.append(score)
            except BudgetExhausted:
                raise
            except Exception:
                self.emit(run, "abstain", agent=agent, dimension=dimension)
        return scores

    @staticmethod
    def penalty(scores: list[DimensionScore], objections: list[Objection]) -> list[DimensionScore]:
        updates = []
        for score in scores:
            accepted = list({(item.claim.evidence_id, item.claim.quote): item for item in objections
                             if item.dimension == score.dimension}.values())
            if accepted:
                ids = sorted(set(score.evidence_ids) | {item.claim.evidence_id for item in accepted})
                score = score.model_copy(update={
                    "score": max(0, score.score - 0.5 * min(2, len(accepted))),
                    "confidence": max(0, score.confidence - 0.1 * len(accepted)),
                    "evidence_ids": ids,
                    "reason": (score.reason + " Accepted objection: " + accepted[0].claim.statement)[:1200],
                })
            updates.append(score)
        return updates

    def validate(self, run: Run, idea: str, idea_id: str) -> VerdictResult:
        evidence = self.retrieve(run, idea)
        assessment = None
        scores: list[DimensionScore] = []
        accepted: list[Objection] = []
        if evidence:
            features = {"sources": float(len({item.card_id for item in evidence})),
                        "platforms": float(len({item.source for item in evidence})),
                        "hours_available": float(run.request.profile.hours_per_week * run.request.profile.weeks_available
                                                 * run.request.profile.team_size)}
            matching = [niche for niche in self.niches(run)
                        if len(niche.get("niche", "")) > 3 and niche["niche"].casefold() in idea.casefold()]
            features["rising_niches"] = float(sum(item.get("trend") == "rising" for item in matching))
            features["saturated_niches"] = float(sum(item.get("trend") == "saturated" for item in matching))
            with ThreadPoolExecutor(max_workers=4) as executor:
                futures = [executor.submit(self.one_scorer, run, idea, evidence, agent, dimensions, features)
                           for agent, dimensions in SCORERS]
                scores = [score for future in futures for score in future.result()]
            try:
                assessment = self.model(run, "Feasibility and Gate Assessment",
                                        {"idea": idea, "profile": serialize(run.request.profile),
                                         "task": "Estimate effort in person-hours. Cite exact evidence for any legal or safety "
                                                 "blocker or existing same-feature same-user product.",
                                         "evidence": serialize(evidence)}, FeasibilityAssessment)
            except BudgetExhausted:
                raise
            except Exception:
                self.emit(run, "abstain", agent="Feasibility and Gate Assessment")
            objections = self.skeptic(run, idea, evidence)
            accepted = [item for item in objections[:4] if self.review(run, idea, item.claim, evidence)]
        blocker = assessment.risk_blocker if assessment else None
        duplicate = assessment.duplicate if assessment else None
        run.initial_scores[idea_id] = scores
        run.accepted_objections[idea_id] = accepted
        request = VerdictRequest(
            idea_id=idea_id, version=run.request.version, run_id=run.id, profile=run.request.profile,
            scores=self.penalty(scores, accepted), evidence=evidence,
            estimated_hours=assessment.estimated_hours if assessment else None,
            risk_blocker=blocker.statement if blocker and self.review(run, idea, blocker, evidence) else None,
            duplicate_product=duplicate.statement if duplicate and self.review(run, idea, duplicate, evidence) else None,
        )
        run.validations[idea_id] = request
        return self.call(run, "Verdict Engine", "verdict", request.model_dump(mode="json"),
                         lambda: self.services.verdict(request))

    def execute(self, run: Run) -> None:
        if run.mode == "validate" and len(run.request.idea.strip()) < 20 and run.answer is None:
            self.status(run, "needs_answer", question="Who is the target user, and what problem does the idea solve?")
            return
        minimum = Budget(steps=65 if run.mode == "discover" else 22,
                         tokens=400000 if run.mode == "discover" else 136000,
                         cost_usd=0.06 if run.mode == "discover" else 0.03)
        budget = run.request.budget
        if budget.steps < minimum.steps or budget.tokens < minimum.tokens or budget.cost_usd + 1e-9 < minimum.cost_usd:
            self.status(run, "needs_approval", requested_budget=minimum.model_dump())
            return
        self.decision(run, "workflow-context", "workflow_context", {
            "mode": run.mode, "request": run.request.model_dump(mode="json"), "answer": run.answer,
            "debate_prompt_sha256": sha256(PROMPT.encode()).hexdigest(),
            "critic_prompt_sha256": CRITIC_PROMPTS_HASH,
            "rubric_version": os.getenv("VETT_RUBRIC_VERSION", "v1"),
            "ollama_model": os.getenv("OLLAMA_MODEL") or "llama3.2:3b",
        })
        self.status(run, "running")
        try:
            if run.mode == "discover":
                run.proposals = self.discover(run)
                for proposal in run.proposals:
                    idea = f"{proposal.name}: {proposal.description}"
                    run.verdicts.append(self.validate(run, idea, str(uuid5(NAMESPACE_URL, idea))))
            else:
                idea = run.request.idea if run.answer is None else f"{run.request.idea}\n{run.answer}"
                idea_id = run.request.idea_id or str(uuid5(NAMESPACE_URL, idea))
                run.verdicts = [self.validate(run, idea, idea_id)]
            self.decision(run, "workflow-finished", "workflow_finished", {"last_step": run.steps},
                          {"status": "complete", "verdicts": serialize(run.verdicts),
                           "proposals": serialize(run.proposals)})
            self.status(run, "complete", verdicts=serialize(run.verdicts), proposals=serialize(run.proposals))
        except BudgetExhausted:
            run.error = "Approved hard budget exhausted"
            self.decision(run, "workflow-finished", "workflow_finished", {"last_step": run.steps},
                          {"status": "failed", "error": run.error})
            self.status(run, "failed", detail=run.error)
        except Exception as exc:
            run.error = type(exc).__name__
            self.decision(run, "workflow-finished", "workflow_finished", {"last_step": run.steps},
                          {"status": "failed", "error": run.error})
            self.status(run, "failed", detail=run.error)

    def challenge(self, run: Run, request: ChallengeRequest) -> VerdictResult:
        previous = run.validations[request.idea_id]
        ideas = {str(uuid5(NAMESPACE_URL, f"{item.name}: {item.description}")): f"{item.name}: {item.description}"
                 for item in run.proposals}
        idea = ideas.get(request.idea_id) or "\n".join(filter(None, (run.request.idea, run.answer)))
        existing = run.accepted_objections[request.idea_id]
        seen = {(item.dimension, item.claim.evidence_id, item.claim.quote) for item in existing}
        candidates = self.skeptic(run, idea, previous.evidence, request)
        supported = [item for item in candidates[:4] if item.dimension == request.dimension
                     and (item.dimension, item.claim.evidence_id, item.claim.quote) not in seen
                     and self.review(run, idea, item.claim, previous.evidence, challenge=request)]
        if not supported:
            return next(item for item in run.verdicts if item.idea_id == request.idea_id)
        objections = existing + supported
        updated = previous.model_copy(update={"scores": self.penalty(run.initial_scores[request.idea_id], objections),
                                              "version": previous.version + 1})
        verdict = self.call(run, "Verdict Engine", "verdict", updated.model_dump(mode="json"),
                            lambda: self.services.verdict(updated))
        run.validations[request.idea_id] = updated
        run.accepted_objections[request.idea_id] = objections
        run.verdicts = [verdict if item.idea_id == request.idea_id else item for item in run.verdicts]
        self.emit(run, "challenge", idea_id=request.idea_id, accepted=len(supported))
        return verdict


def serialize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [serialize(item) for item in value]
    return value
