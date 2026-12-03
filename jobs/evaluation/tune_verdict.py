import argparse
import itertools
import json
from pathlib import Path

from pydantic import BaseModel
from yaml import safe_dump

from schemas import Verdict
from schemas.scoring import VerdictRequest
from services.scorer_verdict.src.engine import Rules, decide, load_rules

LABELS: tuple[Verdict, ...] = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")


class LabelledIdea(BaseModel):
    request: VerdictRequest
    label: Verdict
    reviewed_by: list[str]


def measure(rows: list[LabelledIdea], rules: Rules) -> dict:
    matrix = {actual: dict.fromkeys(LABELS, 0) for actual in LABELS}
    for row in rows:
        matrix[row.label][decide(row.request, rules).verdict] += 1
    return {
        "confusion_matrix": matrix, "rows": len(rows),
        "correct": sum(matrix[label][label] for label in LABELS),
        "human_no_go_predicted_go": matrix["NO-GO"]["GO"],
    }


def tune(rows: list[LabelledIdea], rules: Rules) -> tuple[Rules, dict]:
    original = rules.thresholds
    before = measure(rows, rules)
    best_rules, best_report = rules, before
    best_rank = (before["human_no_go_predicted_go"], -before["correct"], 0.0)

    def consider(candidate: Rules, distance: float) -> None:
        nonlocal best_rules, best_report, best_rank
        report = measure(rows, candidate)
        rank = (report["human_no_go_predicted_go"], -report["correct"], distance)
        if rank < best_rank:
            best_rules, best_report, best_rank = candidate, report, rank

    for go_delta, no_delta, floor_delta in itertools.product(range(-5, 11, 5), range(-5, 6, 5), (0, 0.25, 0.5)):
        thresholds = {**original, "go": original["go"] + go_delta, "no_go": original["no_go"] + no_delta,
                      "dimension_floor": original["dimension_floor"] + floor_delta}
        if not 0 <= thresholds["no_go"] <= thresholds["go"] <= 100 or thresholds["dimension_floor"] > 5:
            continue
        candidate = rules.model_copy(update={"thresholds": thresholds})
        consider(candidate, abs(go_delta) / 5 + abs(no_delta) / 5 + abs(floor_delta) * 4)

    threshold_candidate = best_rules
    shift_distance = best_rank[-1] + 1
    for goal in {row.request.profile.goal for row in rows}:
        weights = threshold_candidate.weights[goal]
        for donor, receiver in itertools.permutations(weights, 2):
            if weights[donor] <= 5:
                continue
            revised = {**weights, donor: weights[donor] - 5, receiver: weights[receiver] + 5}
            candidate = threshold_candidate.model_copy(update={
                "weights": {**threshold_candidate.weights, goal: revised},
            })
            consider(candidate, shift_distance)

    return best_rules, {
        "original_thresholds": original, "selected_thresholds": best_rules.thresholds,
        "original_weights": rules.weights, "selected_weights": best_rules.weights,
        "before": before, "after": best_report,
        "note": "Both matrices use the calibration rows. They describe fit to this set.",
    }


def load_labels(path: Path) -> list[LabelledIdea]:
    rows = [LabelledIdea.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    if not rows or any(not any(name.strip() for name in row.reviewed_by) for row in rows):
        raise ValueError("Provide labelled ideas and record who reviewed them.")
    if len({row.request.idea_id for row in rows}) != len(rows):
        raise ValueError("Provide one row per idea.")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", type=Path, default=Path("eval/labelled_ideas.jsonl"))
    parser.add_argument("--rules", type=Path, default=Path("config/verdict_rules.yaml"))
    parser.add_argument("--output", type=Path, default=Path("eval/verdict_tuning.json"))
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--holdout", type=Path)
    args = parser.parse_args()
    rows = load_labels(args.labels)
    original = load_rules(args.rules)
    candidate, report = tune(rows, original)
    if args.holdout:
        holdout = load_labels(args.holdout)
        if {row.request.idea_id for row in holdout} & {row.request.idea_id for row in rows}:
            raise ValueError("Calibration and holdout ideas must be different.")
        report["holdout"] = {"before": measure(holdout, original), "after": measure(holdout, candidate)}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.candidate:
        args.candidate.write_text(safe_dump(candidate.model_dump(mode="json"), sort_keys=False), encoding="utf-8")
    print(json.dumps(report, indent=2))
