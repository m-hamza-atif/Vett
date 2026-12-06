import json

from schemas.passages import relevant_passage
from schemas.scoring import ScoreRequest
from services.scorer_verdict.src.scoring import scoring_messages

from test_verdict import example


def test_scoring_keeps_relevant_tail_with_original_citation():
    case = example()
    source = case.evidence[0]
    tail = "Analysts manually reconcile loan servicing exports to find unmatched balances."
    quote = "Company background and unrelated sales information. " * 10 + tail
    request = ScoreRequest(
        idea="Reconcile loan servicing exports and identify unmatched balances.",
        profile=case.profile, dimension="demand_pain",
        evidence=[source.model_copy(update={"quote": quote})],
    )
    excerpt = json.loads(scoring_messages(request)[1]["content"])["evidence"][0]
    assert excerpt["evidence_id"] == source.evidence_id
    assert tail in excerpt["quote"] and excerpt["quote"] in quote
    assert len(excerpt["quote"]) <= 350


def test_short_citation_is_preserved_verbatim():
    quote = "  Manually search through spreadsheets.  "
    assert relevant_passage(quote, "conference follow-up", 100) == quote
