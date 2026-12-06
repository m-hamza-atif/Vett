import argparse
import csv
import json
from pathlib import Path

from schemas.scoring import ScoreRequest
from services.scorer_verdict.src.scoring import RUBRIC, checked_draft

FIELDS = ("idea_id", "dimension", "idea", "evidence", "rubric_anchors",
          "score", "confidence", "evidence_ids", "reason", "reviewed")


def one_line(value: str) -> str:
    return " ".join(value.split())


def safe_cell(value: str) -> str:
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def export(source: Path, target: Path) -> None:
    rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    if any(row.get("dataset_version") != "v2" for row in rows):
        raise ValueError("Use the refreshed v2 held-out split.")
    if target.exists():
        with target.open(encoding="utf-8-sig", newline="") as stream:
            if any(row["reviewed"].strip().upper() == "YES" for row in csv.DictReader(stream)):
                raise ValueError("The review sheet already contains reviewed rows. Export to a different path.")
    with target.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        for row in rows:
            request = row["request"]
            label = row["label"]
            dimension = request["dimension"]
            profile = request["profile"]
            context = (f' | Student profile: {", ".join(profile["skills"])}; '
                       f'{profile["hours_per_week"]} hours per week for {profile["weeks_available"]} weeks; '
                       f'team of {profile["team_size"]}; {profile["compute"]}; {profile["goal"]}.')
            writer.writerow(dict(
                idea_id=row["idea_id"], dimension=dimension, idea=safe_cell(one_line(request["idea"]) + context),
                evidence=safe_cell(" | ".join(f'{item["evidence_id"]}: {one_line(item["quote"])}'
                                              for item in request["evidence"])),
                rubric_anchors=" | ".join(f"{anchor}: {value}" for anchor, value in
                                          RUBRIC["dimensions"][dimension]["anchors"].items()),
                score="ABSTAIN" if label["score"] is None else label["score"], confidence=label["confidence"],
                evidence_ids=" ".join(label["evidence_ids"]), reason=safe_cell(one_line(label["reason"])),
                reviewed="",
            ))


def collect(source: Path, target: Path, review_sheet: Path) -> None:
    original = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
    if any(row.get("dataset_version") != "v2" for row in original):
        raise ValueError("Use the refreshed v2 held-out split.")
    by_key = {(row["idea_id"], row["request"]["dimension"]): row for row in original}
    selected = {}
    with review_sheet.open(encoding="utf-8-sig", newline="") as stream:
        for item in csv.DictReader(stream):
            if item["reviewed"].strip().upper() != "YES":
                continue
            key = (item["idea_id"], item["dimension"])
            if key in selected:
                raise ValueError(f"Duplicate reviewed row: {key}")
            row = by_key[key].copy()
            score = item["score"].strip()
            label = {"score": None if score.upper() == "ABSTAIN" else float(score),
                     "confidence": float(item["confidence"]),
                     "evidence_ids": item["evidence_ids"].split(), "reason": item["reason"]}
            row["label"] = checked_draft(json.dumps(label), ScoreRequest.model_validate(row["request"])).model_dump()
            row["completion"] = [{"role": "assistant", "content": json.dumps(row["label"], ensure_ascii=False)}]
            row["reviewed"] = True
            selected[key] = row
    if len(selected) < 60:
        raise ValueError(f"Mark at least 60 rows YES. Currently valid: {len(selected)}")
    target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in selected.values()), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["export", "collect"])
    parser.add_argument("--source", type=Path, default=Path("eval/scorer/review_test.jsonl"))
    parser.add_argument("--sheet", type=Path, default=Path("eval/scorer/review.csv"))
    parser.add_argument("--reviewed", type=Path, default=Path("eval/scorer/reviewed_test.jsonl"))
    args = parser.parse_args()
    if args.action == "export":
        export(args.source, args.sheet)
    else:
        collect(args.source, args.reviewed, args.sheet)
