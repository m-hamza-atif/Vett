from typing import Literal

from pydantic import BaseModel, Field

from schemas import StudentProfile

Stage = Literal["queued", "running", "needs_answer", "needs_approval", "complete", "failed"]


class Budget(BaseModel):
    steps: int = Field(default=56, ge=1, le=120)
    tokens: int = Field(default=140000, ge=1, le=400000)
    cost_usd: float = Field(default=0.10, ge=0, le=1)


class WorkflowRequest(BaseModel):
    profile: StudentProfile
    profile_version: int = Field(default=1, ge=1)
    idea_id: str | None = None
    idea: str = Field(default="", max_length=6000)
    niche: str = Field(default="", max_length=500)
    version: int = Field(default=1, ge=1)
    budget: Budget = Field(default_factory=Budget)


class ResumeRequest(BaseModel):
    answer: str | None = Field(default=None, min_length=1, max_length=3000)
    approve: bool | None = None
    budget: Budget | None = None


class ChallengeRequest(BaseModel):
    run_id: str
    idea_id: str
    dimension: Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    claim: str = Field(min_length=1, max_length=1200)
