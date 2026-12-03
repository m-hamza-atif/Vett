from math import ceil
from pathlib import Path

from pydantic import BaseModel, model_validator
from yaml import safe_load

from schemas import Counterfactual, Dimension, GateResult, Gates, Goal, Sensitivity, Verdict, VerdictResult, VerdictVersions
from schemas.scoring import DIMENSIONS, VerdictRequest


class Rules(BaseModel):
    version: str
    thresholds: dict[str, float]
    floor_dimensions: list[Dimension]
    gates: dict[str, dict[str, int | float | str]]
    confidence: dict[str, float]
    sensitivity: dict[str, float]
    weights: dict[Goal, dict[Dimension, float]]

    @model_validator(mode="after")
    def validate_weights(self) -> "Rules":
        for weights in self.weights.values():
            if set(weights) != set(DIMENSIONS) or sum(weights.values()) != 100 or min(weights.values()) <= 0:
                raise ValueError("Each goal requires six positive weights totaling 100")
        if not 0 <= self.thresholds["no_go"] <= self.thresholds["go"] <= 100:
            raise ValueError("Invalid verdict thresholds")
        return self


def load_rules(path: Path) -> Rules:
    return Rules.model_validate(safe_load(path.read_text(encoding="utf-8")))


def gate(passed: bool, detail: str) -> GateResult:
    return GateResult(status="pass" if passed else "fail", detail=detail)


def verified_scores(request: VerdictRequest):
    evidence = {item.evidence_id: item for item in request.evidence}
    scores = {}
    cited = set()
    for score in request.scores:
        ids = sorted(set(score.evidence_ids) & evidence.keys())
        if ids:
            scores[score.dimension] = score.model_copy(update={"evidence_ids": ids})
            cited.update(ids)
    return scores, [evidence[key] for key in sorted(cited)]


def weight_value(scores: dict[Dimension, float], weights: dict[Dimension, float]) -> float:
    return sum(scores[name] * weights[name] for name in DIMENSIONS) / 5


def classify(scores: dict[Dimension, float], weights: dict[Dimension, float], rules: Rules) -> Verdict:
    total = weight_value(scores, weights)
    if total < rules.thresholds["no_go"]:
        return "NO-GO"
    if total >= rules.thresholds["go"] and all(
        scores[name] >= rules.thresholds["dimension_floor"] for name in rules.floor_dimensions
    ):
        return "GO"
    return "PIVOT"


def variants(scores: dict[Dimension, float], weights: dict[Dimension, float],
             weakest: Dimension, rules: Rules):
    for name in DIMENSIONS:
        for direction in (-1, 1):
            delta = weights[name] * rules.sensitivity["relative_weight_change"] * direction
            changed = {other: weight * (1 - delta / (100 - weights[name])) for other, weight in weights.items()}
            changed[name] = weights[name] + delta
            yield f"{name} weight {delta:+g}", scores, changed
    for direction in (-1, 1):
        changed_scores = scores.copy()
        delta = rules.sensitivity["score_change"] * direction
        changed_scores[weakest] = min(5, max(0, scores[weakest] + delta))
        yield f"{weakest} score {delta:+g}", changed_scores, weights


def counterfactual(scores: dict[Dimension, float], weights: dict[Dimension, float],
                   weakest: Dimension, verdict: Verdict, rules: Rules) -> Counterfactual | None:
    if verdict != "GO":
        improved = scores.copy()
        floor = rules.thresholds["dimension_floor"]
        for name in rules.floor_dimensions:
            if improved[name] < floor:
                improved[name] += ceil((floor - improved[name]) * 2) / 2
        for name in sorted(DIMENSIONS, key=lambda key: -weights[key]):
            while classify(improved, weights, rules) != "GO" and improved[name] + 0.5 <= 5:
                improved[name] += 0.5
        if classify(improved, weights, rules) != "GO":
            return None
        changes = ", ".join(f"{name} by {improved[name] - scores[name]:g}" for name in DIMENSIONS
                            if improved[name] > scores[name])
        return Counterfactual(change=f"Increase {changes}", new_score=round(weight_value(improved, weights), 4),
                              new_verdict="GO")
    for steps in range(1, 11):
        candidates = []
        for name in DIMENSIONS:
            change = steps / 2
            if scores[name] + change > 5:
                continue
            improved = {**scores, name: scores[name] + change}
            if classify(improved, weights, rules) != "GO":
                continue
            if any(
                classify(variant, varied_weights, rules) != "GO"
                for _, variant, varied_weights in variants(improved, weights, weakest, rules)
            ):
                continue
            candidates.append((weight_value(improved, weights), name))
        if candidates:
            total, name = max(candidates)
            return Counterfactual(change=f"Increase {name} by {steps / 2:g}", new_score=round(total, 4), new_verdict="GO")
    return None


def decide(request: VerdictRequest, rules: Rules) -> VerdictResult:
    scored, cited = verified_scores(request)
    sources = {str(item.url).rstrip("/") for item in cited}
    platforms = {item.source for item in cited}
    evidence_rules = rules.gates["evidence"]
    enough = (len(sources) >= int(evidence_rules["min_sources"]) and
              len(platforms) >= int(evidence_rules["min_platforms"]) and len(scored) == len(DIMENSIONS))
    profile = request.profile
    hours = profile.hours_per_week * profile.weeks_available * profile.team_size
    estimate = request.estimated_hours
    feasibility = (f"{hours - estimate:g} hours remaining" if estimate is not None and estimate <= hours
                   else f"{estimate - hours:g} additional hours required" if estimate is not None
                   else "Build effort estimate unavailable")
    differentiation = scored.get("differentiation")
    duplicate_ok = not request.duplicate_product or (
        differentiation is not None and differentiation.score >= float(rules.gates["duplicate"]["min_differentiation"])
    )
    gates = Gates(
        evidence=gate(enough, f"{len(sources)} sources on {len(platforms)} platforms and {len(scored)}/6 supported scores"),
        feasibility=gate(estimate is not None and estimate <= hours, feasibility),
        risk=gate(not request.risk_blocker, request.risk_blocker or "No blocker supplied"),
        duplicate=gate(duplicate_ok, request.duplicate_product or "No direct duplicate supplied"),
    )
    weights = rules.weights[profile.goal]
    confidence = (rules.confidence["mean_weight"] * sum(score.confidence for score in scored.values()) / 6
                  + rules.confidence["evidence_weight"] * min(1, len(sources) / rules.confidence["target_sources"]))
    strengths = {name: item.score for name, item in scored.items()}
    weakest = min(strengths, key=lambda name: (strengths[name], name)) if strengths else None
    verdict: Verdict = "INSUFFICIENT_EVIDENCE"
    total = 0.0
    rounds = 0
    flips: list[str] = []
    suggestion = None
    if gates.evidence.status == "pass":
        if any(item.status == "fail" for item in (gates.feasibility, gates.risk, gates.duplicate)):
            verdict = "NO-GO"
        elif confidence >= rules.thresholds["confidence"]:
            total = weight_value(strengths, weights)
            verdict = classify(strengths, weights, rules)
            least_confident = min(scored, key=lambda name: (scored[name].confidence, scored[name].score, name))
            for label, changed, changed_weights in variants(strengths, weights, least_confident, rules):
                rounds += 1
                alternative = classify(changed, changed_weights, rules)
                if alternative != verdict:
                    flips.append(f"{label}: {alternative}")
            if verdict != "GO" or flips:
                suggestion = counterfactual(strengths, weights, least_confident, verdict, rules)
    return VerdictResult(
        idea_id=request.idea_id, version=request.version, run_id=request.run_id, verdict=verdict,
        stability="BORDERLINE" if flips else "STABLE", score=round(total, 4), confidence=round(confidence, 4),
        gates=gates, weights=weights, thresholds=rules.thresholds, scores=list(scored.values()),
        weakest_dimension=weakest, what_would_make_go=suggestion, sensitivity=Sensitivity(runs=rounds, flipped=flips),
        versions=VerdictVersions(engine=rules.version, rubrics="v1", profile_weights=rules.version),
    )
