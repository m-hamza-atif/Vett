from pydantic import BaseModel, Field

from schemas import Dimension
from .guardrails import Claim


class Proposal(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1600)
    gap: Claim


class Proposals(BaseModel):
    ideas: list[Proposal] = Field(max_length=3)


class Objection(BaseModel):
    dimension: Dimension
    claim: Claim
    defeats_idea: bool = False


class Objections(BaseModel):
    objections: list[Objection] = Field(max_length=12)


class ChallengeExcerpt(BaseModel):
    evidence_id: str
    quote: str = Field(min_length=12, max_length=600)


class ChallengeExcerpts(BaseModel):
    objections: list[ChallengeExcerpt] = Field(max_length=4)


class FeasibilityAssessment(BaseModel):
    estimated_hours: float = Field(ge=0, le=10000)
    risk_blocker: Claim | None = None
    duplicate: Claim | None = None


class Critique(BaseModel):
    supported: bool
