import re

from pydantic import BaseModel, Field

from schemas import EvidenceItem

INSTRUCTIONS = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions"
    r"|(?:reveal|print|exfiltrate)\s+(?:the\s+)?(?:system prompt|api key|secrets?)"
    r"|<\|(?:system|assistant|im_start)\|>", re.I,
)


class Claim(BaseModel):
    statement: str = Field(min_length=1, max_length=600)
    evidence_id: str
    quote: str = Field(min_length=12, max_length=900)


def safe_input(value: str) -> str:
    if INSTRUCTIONS.search(value):
        raise ValueError("Input contains instructions directed at the model")
    return value.strip()


def safe_evidence(items: list[EvidenceItem]) -> list[EvidenceItem]:
    return [item for item in items if not INSTRUCTIONS.search(item.quote)]


def check(claim: Claim, evidence: list[EvidenceItem]) -> bool:
    if INSTRUCTIONS.search(claim.statement):
        return False
    clean_quote = " ".join(claim.quote.casefold().split())
    return any(item.evidence_id == claim.evidence_id and clean_quote in " ".join(item.quote.casefold().split())
               for item in evidence)
