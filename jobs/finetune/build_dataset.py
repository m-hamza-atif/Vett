import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel, Field, create_model

from schemas import EvidenceItem, StudentProfile
from schemas.scoring import DIMENSIONS, ScoreDraft, ScoreRequest
from jobs.finetune.scenario_facts import FINDINGS, REVIEW_FINDINGS
from services.kb_analyst.src.store import chunks
from services.scorer_verdict.src.scoring import RUBRIC, SYSTEM, local_chat, scoring_messages
from services.scouts_tools.src.ingest import SNAPSHOT, read_snapshot

class GroundedDraft(BaseModel):
    score: int | None = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_id: str
    supporting_quote: str
    reason: str = Field(min_length=1, max_length=260)


Batch = create_model("RubricDrafts", **{name: (GroundedDraft, ...) for name in DIMENSIONS})
ANCHORS = {dimension: RUBRIC["dimensions"][dimension]["anchors"] for dimension in DIMENSIONS}


def words(text: str) -> list[str]:
    return re.findall(r"\b\w+\b", text.casefold())


def phrases(text: str) -> set[tuple[str, ...]]:
    tokens = words(text)
    return {tuple(tokens[index:index + 4]) for index in range(len(tokens) - 3)}


EXAMPLE_PHRASES = set().union(
    *(phrases(item["example"]["reason"]) for item in RUBRIC["dimensions"].values())
)


def grounded_label(draft: GroundedDraft, request: ScoreRequest, expected: int | None) -> ScoreDraft:
    cited = request.evidence[-1]
    if expected is None:
        missing = {
            "demand_pain": "independent reports describing how often the problem occurs or what it costs",
            "competition": "a comparison of alternatives for the target users",
            "differentiation": "comparative evidence of an unmet need or an advantage over alternatives",
            "feasibility": "a scoped build and an effort estimate for this student",
            "risk": "a review of relevant risks, controls, and dependencies",
            "learning": "the student's expected contribution and what the final artifact would demonstrate",
        }
        return ScoreDraft(score=None, confidence=0, evidence_ids=[cited.evidence_id],
                          reason=f"This product excerpt does not supply {missing[request.dimension]}.")
    quote = " ".join(draft.supporting_quote.casefold().split())
    source = " ".join(cited.quote.casefold().split())
    leakage = bool(phrases(draft.reason) & (EXAMPLE_PHRASES - phrases(cited.quote)))
    matching_draft = (draft.score == expected and draft.evidence_id == cited.evidence_id
                      and len(words(quote)) >= 8 and quote in source and not leakage)
    excerpt = draft.supporting_quote.strip() if matching_draft else cited.quote.removeprefix("Practice finding: ")
    return ScoreDraft(score=expected, confidence=0.85, evidence_ids=[cited.evidence_id],
                      reason=f'The practice finding supports the score of {expected}: “{excerpt}”')


def write_rows(path: Path, rows: list[dict]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    temporary.replace(path)


def build(directory: Path, *, pilot: bool = False) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    cached = directory / "grounded_drafts_v2.jsonl"
    completed = {}
    if cached.exists():
        for line in cached.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            completed[row.get("case_key", row["idea_id"])] = row["drafts"]
    tuning_path = Path("eval/labelled_ideas.jsonl")
    excluded = set()
    if tuning_path.exists():
        for line in tuning_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                excluded.add(json.loads(line)["idea_id"])
    groups = defaultdict(list)
    for card in read_snapshot(SNAPSHOT):
        if card.id not in excluded:
            groups[card.source].append(card)
    selected = []
    for source, count in (("hn", 17), ("github", 8), ("yc", 40)):
        minimum_words = 25 if source == "github" else 50
        qualified = [card for card in groups[source] if len(card.text.split()) >= minimum_words]
        ranked = sorted(qualified, key=lambda card: hashlib.sha256(card.id.encode()).digest())
        if len(ranked) < count:
            raise ValueError(f"Not enough cards from {source}")
        selected.extend(ranked[:count])
    ordered = sorted(selected, key=lambda card: hashlib.sha256(f"split-v2:{card.id}".encode()).digest())
    train, review = [], []
    for index, card in enumerate(ordered[:4] if pilot else ordered):
        profile = StudentProfile(user_id="training-example", skills=["Python", "SQL", "web development"],
                                 hours_per_week=8 + index % 3 * 2, weeks_available=6, team_size=2,
                                 compute="laptop", goal="course_project", interests=card.niche_tags[:3])
        evidence = [
            EvidenceItem(evidence_id=f"{card.id}#c{index}", card_id=card.id, quote=text[:350],
                         source=card.source, url=card.url, retrieved_at=card.fetched_at)
            for index, text in enumerate(chunks(card)[:2])
        ]
        requests = []
        targets = {}
        for position, dimension in enumerate(DIMENSIONS):
            actual_only = (index < 12 or 52 <= index < 64) and position == index % len(DIMENSIONS)
            target = None if actual_only else (index // 6 + position) % 6
            targets[dimension] = target
            supplied = evidence
            if target is not None:
                finding_id = f"practice-{card.id}-{dimension}"
                facts = FINDINGS if index < 52 else REVIEW_FINDINGS
                finding = EvidenceItem(
                    evidence_id=f"{finding_id}#c0", card_id=finding_id, source="hypothetical_practice",
                    quote=f"Practice finding: {facts[dimension][target]}",
                    url=f"https://example.invalid/vett/{finding_id}", retrieved_at=card.fetched_at,
                )
                supplied = [*evidence, finding]
            requests.append(ScoreRequest(idea=f"{card.name}: {card.summary}", profile=profile,
                                         dimension=dimension, evidence=supplied))
        case_key = hashlib.sha256(
            json.dumps({request.dimension: request.evidence[-1].quote for request in requests},
                       sort_keys=True).encode()
        ).hexdigest()
        if index < 52 and card.id in completed:
            completed.setdefault(case_key, completed[card.id])
        if case_key not in completed:
            payload = {"idea": requests[0].idea, "profile": profile.model_dump(mode="json"),
                       "real_context": [item.model_dump(mode="json") for item in evidence],
                       "case_evidence": {
                           request.dimension: {"evidence_id": request.evidence[-1].evidence_id,
                                               "quote": request.evidence[-1].quote}
                           for request in requests
                       }, "rubrics": ANCHORS}
            messages = [{"role": "system", "content": SYSTEM + "\nFor this batch make one decision per dimension. "
                         "For a numeric score, copy an exact supporting quote of at least four words from the cited evidence "
                         "and explain why it meets the chosen anchor. An existing product alone says little about its demand, "
                         "competitive landscape, or risk. For abstention, leave supporting_quote empty and explain the missing "
                         "information. Use only the evidence attached to that dimension in case_evidence. "
                         "A practice finding is a hypothetical fact supplied for the exercise and may support a score."},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
            for attempt in range(2):
                try:
                    drafts = Batch.model_validate_json(local_chat(messages, Batch.model_json_schema()))
                    values = {request.dimension: grounded_label(getattr(drafts, request.dimension), request,
                                                               targets[request.dimension])
                              .model_dump(mode="json") for request in requests}
                    break
                except ValueError:
                    if attempt == 1:
                        raise
                    messages.append({"role": "user", "content": "Keep reasons concise and return the full six-key JSON object."})
            completed[case_key] = values
            with cached.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"idea_id": card.id, "case_key": case_key,
                                         "drafts": values}, ensure_ascii=False) + "\n")
        for request in requests:
            cached_draft = completed[case_key][request.dimension]
            target = targets[request.dimension]
            cited = request.evidence[-1]
            excerpt = cached_draft["reason"].partition("“")[2].removesuffix("”")
            if excerpt not in cited.quote or not excerpt:
                excerpt = cited.quote.removeprefix("Practice finding: ")
            reason = (cached_draft["reason"] if target is None
                      else f'The practice finding supports the score of {target}: “{excerpt}”')
            draft = ScoreDraft(score=target, confidence=0 if target is None else 0.85,
                               evidence_ids=[cited.evidence_id], reason=reason).model_dump(mode="json")
            row = {"idea_id": card.id, "dataset_version": "v2", "request": request.model_dump(mode="json"),
                   "case_type": "public_context" if targets[request.dimension] is None else "practice_case",
                   "prompt": scoring_messages(request),
                   "completion": [{"role": "assistant", "content": json.dumps(draft, ensure_ascii=False)}],
                   "reviewed": False, "label": draft}
            (train if index < 52 else review).append(row)
        numeric = sum(item["score"] is not None for item in completed[case_key].values())
        print(f"{index + 1}/{4 if pilot else len(ordered)} ideas drafted ({numeric}/6 numeric scores)", flush=True)
    if pilot:
        return
    write_rows(directory / "train.jsonl", train)
    write_rows(directory / "review_test.jsonl", review)
    print(f"{len(train)} training rows and {len(review)} held-out rows")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("eval/scorer"))
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    build(args.out, pilot=args.pilot)
