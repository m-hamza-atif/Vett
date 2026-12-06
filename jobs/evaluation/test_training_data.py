import csv
import json
from collections import Counter
from pathlib import Path

from jobs.finetune.review_labels import FIELDS
from jobs.finetune.scenario_facts import FINDINGS, REVIEW_FINDINGS
from schemas.scoring import ScoreRequest
from services.scorer_verdict.src.scoring import checked_draft

DIRECTORY = Path("eval/scorer")


def test_dataset_uses_separate_ideas_and_practice_findings() -> None:
    splits = {
        "train": ("train.jsonl", FINDINGS, 312),
        "review": ("review_test.jsonl", REVIEW_FINDINGS, 78),
    }
    keys_by_split = {}
    findings_by_split = {}
    for name, (filename, facts, expected_rows) in splits.items():
        lines = (DIRECTORY / filename).read_text(encoding="utf-8").splitlines()
        assert len(lines) == expected_rows
        counts: Counter[str] = Counter()
        findings = set()
        keys = set()
        for line in lines:
            row = json.loads(line)
            assert row["dataset_version"] == "v2"
            assert row["reviewed"] is False
            request = ScoreRequest.model_validate(row["request"])
            label = checked_draft(json.dumps(row["label"]), request)
            assert row["label"] == json.loads(row["completion"][0]["content"])
            key = row["idea_id"], request.dimension
            assert key not in keys
            keys.add(key)
            counts[row["case_type"]] += 1
            cited = next(evidence for evidence in request.evidence if evidence.evidence_id == label.evidence_ids[0])
            if row["case_type"] == "practice_case":
                assert label.score is not None and label.score.is_integer()
                assert cited.source == "hypothetical_practice"
                expected = facts[request.dimension][int(label.score)]
                assert cited.quote == "Practice finding: " + expected
                excerpt = label.reason.split("“", 1)[1].removesuffix("”")
                assert excerpt in cited.quote
                findings.add(cited.quote)
            else:
                assert row["case_type"] == "public_context"
                assert cited.source != "hypothetical_practice"
                assert label.score is None and label.confidence == 0
        assert counts == {"practice_case": expected_rows - 12, "public_context": 12}
        keys_by_split[name] = {key[0] for key in keys}
        findings_by_split[name] = findings

    assert keys_by_split["train"].isdisjoint(keys_by_split["review"])
    assert findings_by_split["train"].isdisjoint(findings_by_split["review"])


def test_review_csv_has_one_physical_line_per_case() -> None:
    path = DIRECTORY / "review.csv"
    raw = path.read_text(encoding="utf-8-sig").splitlines()
    assert len(raw) == 79
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        assert tuple(reader.fieldnames or []) == FIELDS
        rows = list(reader)
    assert len(rows) == 78
    expected = {
        (row["idea_id"], row["request"]["dimension"])
        for line in (DIRECTORY / "review_test.jsonl").read_text(encoding="utf-8").splitlines()
        if (row := json.loads(line))
    }
    assert {(row["idea_id"], row["dimension"]) for row in rows} == expected
    assert all(row["reviewed"].strip().upper() in {"", "YES"} for row in rows)
