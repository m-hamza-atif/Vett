from datetime import UTC, datetime
from pathlib import Path

import pytest

from schemas import DimensionScore, EvidenceItem, StudentProfile
from schemas.scoring import DIMENSIONS, VerdictRequest
from services.scorer_verdict.src.engine import decide, load_rules

RULES = load_rules(Path("config/verdict_rules.yaml"))


def example(values=(3.5, 2, 3, 4, 3.5, 4.5), confidence=0.8) -> VerdictRequest:
    evidence = [EvidenceItem(evidence_id=f"id-{i}#c0", card_id=f"id-{i}", quote="Independent evidence.",
                             source="hn" if i < 2 else "github", url=f"https://example.com/{i}",
                             retrieved_at=datetime.now(UTC)) for i in range(3)]
    profile = StudentProfile(user_id="test", skills=["Python"], hours_per_week=10, weeks_available=8,
                             team_size=1, compute="laptop", goal="portfolio", interests=[])
    scores = [DimensionScore(dimension=dimension, score=value, confidence=confidence,
                             evidence_ids=[item.evidence_id for item in evidence], features={},
                             reason="Worked example", rubric_version="v1", model="fixture")
              for dimension, value in zip(DIMENSIONS, values)]
    return VerdictRequest(idea_id="idea", run_id="run", profile=profile, scores=scores,
                          evidence=evidence, estimated_hours=80)


def test_worked_example_and_sensitivity() -> None:
    result = decide(example(), RULES)
    assert (result.verdict, result.score, result.stability) == ("GO", 70.5, "BORDERLINE")
    assert result.sensitivity.runs == 14
    assert any("feasibility weight -5" in flip for flip in result.sensitivity.flipped)
    assert result.what_would_make_go is not None
    request = example((3.5, 3, 3, 4, 3.5, 4.5))
    assert decide(request, RULES).score == 73.5
    assert decide(request, RULES) == decide(request, RULES)


@pytest.mark.parametrize(("updates", "gate_name"), [
    ({"estimated_hours": 80.1}, "feasibility"),
    ({"estimated_hours": None}, "feasibility"),
    ({"risk_blocker": "Illegal data use"}, "risk"),
])
def test_no_go_gates(updates, gate_name) -> None:
    result = decide(example().model_copy(update=updates), RULES)
    assert result.verdict == "NO-GO"
    assert getattr(result.gates, gate_name).status == "fail"


def test_duplicate_threshold() -> None:
    for differentiation, expected in ((2.99, "fail"), (3, "pass")):
        request = example((3.5, 2, differentiation, 4, 3.5, 4.5)).model_copy(
            update={"duplicate_product": "Existing same-feature product"}
        )
        assert decide(request, RULES).gates.duplicate.status == expected


def test_fewer_sources_and_one_platform() -> None:
    request = example()
    for evidence in (request.evidence[:2], [e.model_copy(update={"source": "hn"}) for e in request.evidence]):
        result = decide(request.model_copy(update={"evidence": evidence}), RULES)
        assert result.verdict == "INSUFFICIENT_EVIDENCE"
        assert result.gates.evidence.status == "fail"


def test_invalid_evidence_cannot_support_a_dimension() -> None:
    request = example()
    request.scores[0] = request.scores[0].model_copy(update={"evidence_ids": ["fake#c0"]})
    assert decide(request, RULES).verdict == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize(("score", "expected"), [
    (2.499, "NO-GO"), (2.5, "PIVOT"), (3.499, "PIVOT"), (3.5, "GO"),
])
def test_thresholds(score, expected) -> None:
    assert decide(example((score,) * 6), RULES).verdict == expected


def test_floor_and_confidence() -> None:
    assert decide(example((5, 1.499, 5, 5, 5, 5)), RULES).verdict == "PIVOT"
    assert decide(example((5, 1.5, 5, 5, 5, 5)), RULES).verdict == "GO"
    assert decide(example((4,) * 6, confidence=0.45), RULES).verdict == "INSUFFICIENT_EVIDENCE"
    assert decide(example((4,) * 6, confidence=0.46), RULES).verdict == "GO"


def test_minimum_suggestion() -> None:
    result = decide(example((3.4,) * 6), RULES)
    assert result.verdict == "PIVOT"
    assert result.what_would_make_go is not None
    assert result.what_would_make_go.change == "Increase feasibility by 0.5"
    assert result.what_would_make_go.new_verdict == "GO"
