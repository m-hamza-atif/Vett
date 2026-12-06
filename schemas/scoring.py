from typing import get_args

from pydantic import BaseModel, Field, model_validator

from schemas import Dimension, DimensionScore, EvidenceItem, StudentProfile

DIMENSIONS: tuple[Dimension, ...] = get_args(Dimension)


class ScoreRequest(BaseModel):
    idea: str = Field(min_length=1, max_length=6000)
    profile: StudentProfile
    dimension: Dimension
    evidence: list[EvidenceItem] = Field(min_length=1, max_length=20)
    features: dict[str, float] = Field(default_factory=dict)


class ScoreDraft(BaseModel):
    score: float | None = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1, max_length=1200)

    @model_validator(mode="after")
    def abstention_has_zero_confidence(self) -> "ScoreDraft":
        if self.score is None and self.confidence != 0:
            raise ValueError("An abstention requires zero confidence")
        return self


class VerdictRequest(BaseModel):
    idea_id: str
    version: int = Field(default=1, ge=1)
    run_id: str
    profile: StudentProfile
    scores: list[DimensionScore]
    evidence: list[EvidenceItem]
    estimated_hours: float | None = Field(default=None, ge=0)
    risk_blocker: str | None = None
    duplicate_product: str | None = None

    @model_validator(mode="after")
    def valid_scores(self) -> "VerdictRequest":
        names = [score.dimension for score in self.scores]
        if len(names) != len(set(names)):
            raise ValueError("Dimension scores must be unique")
        return self
