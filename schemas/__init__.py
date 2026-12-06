from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, model_validator

Dimension = Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
Goal = Literal["startup", "portfolio", "course_project"]
Verdict = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]


class IdeaCard(BaseModel):
    id: str = Field(min_length=1, pattern=r"^[^#]+$")
    name: str = Field(min_length=1)
    summary: str
    problem: str
    customer: str
    niche_tags: list[str]
    stage: Literal["launched", "seed", "unknown"]
    funding_usd: int | None = Field(ge=0)
    source: str
    url: HttpUrl
    published_at: AwareDatetime | None
    fetched_at: AwareDatetime
    text: str = Field(min_length=1)


class StudentProfile(BaseModel):
    user_id: str
    skills: list[str]
    hours_per_week: int = Field(gt=0)
    weeks_available: int = Field(gt=0)
    team_size: int = Field(gt=0)
    compute: Literal["laptop", "free_gpu", "paid"]
    goal: Goal
    interests: list[str]


class EvidenceItem(BaseModel):
    evidence_id: str = Field(pattern=r"^[^#]+#c[0-9]+$")
    card_id: str
    quote: str
    source: str
    url: HttpUrl
    retrieved_at: AwareDatetime

    @model_validator(mode="after")
    def validate_card_reference(self) -> "EvidenceItem":
        if self.evidence_id.split("#", 1)[0] != self.card_id:
            raise ValueError("evidence_id must reference card_id")
        return self


class DimensionScore(BaseModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    features: dict[str, float]
    reason: str
    rubric_version: str
    model: str


class GateResult(BaseModel):
    status: Literal["pass", "fail"]
    detail: str


class Gates(BaseModel):
    evidence: GateResult
    feasibility: GateResult
    risk: GateResult
    duplicate: GateResult


class Counterfactual(BaseModel):
    change: str
    new_score: float = Field(ge=0, le=100)
    new_verdict: Verdict


class Sensitivity(BaseModel):
    runs: int = Field(ge=0)
    flipped: list[str]


class VerdictVersions(BaseModel):
    engine: str
    rubrics: str
    profile_weights: str


class VerdictResult(BaseModel):
    idea_id: str
    version: int = Field(ge=1)
    run_id: str
    verdict: Verdict
    stability: Literal["STABLE", "BORDERLINE"]
    score: float = Field(ge=0, le=100)
    confidence: float = Field(ge=0, le=1)
    gates: Gates
    weights: dict[Dimension, float]
    thresholds: dict[str, float]
    scores: list[DimensionScore]
    weakest_dimension: Dimension | None
    what_would_make_go: Counterfactual | None
    sensitivity: Sensitivity
    versions: VerdictVersions


class TraceRecord(BaseModel):
    run_id: str
    step_id: str
    parent_step: str | None = None
    agent: str
    kind: Literal["tool_call", "llm_call", "decision"]
    tool: str | None = None
    input: dict[str, object]
    output: dict[str, object] | None = None
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0, ge=0)
    latency_ms: float = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: AwareDatetime
