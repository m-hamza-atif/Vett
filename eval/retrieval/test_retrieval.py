import json
import os
from pathlib import Path

from services.kb_analyst.src.store import KnowledgeBase, SearchRequest
from services.scouts_tools.src.ingest import SNAPSHOT, read_snapshot


def test_retrieval_quality(tmp_path: Path) -> None:
    queries = json.loads(Path(__file__).with_name("queries.json").read_text(encoding="utf-8"))
    cards = read_snapshot(SNAPSHOT)
    assert len(cards) >= 1500
    assert len({card.source for card in cards}) >= 3
    assert len(queries) == 20
    index = KnowledgeBase(Path(os.getenv("VETT_EVAL_INDEX", str(tmp_path))),
                          os.environ["OLLAMA_BASE_URL"], os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"))
    for offset in range(0, len(cards), 64):
        index.upsert(cards[offset:offset + 64])
    by_id = {card.id: card for card in cards}
    ranks = []
    for query in queries:
        results = index.search(SearchRequest(query=query["query"], limit=5))
        rank = next((position for position, evidence in enumerate(results, 1)
                     if by_id[evidence.card_id].name.casefold() == query["name"].casefold()), 0)
        ranks.append(rank)
        print(f'{query["query"]} => rank {rank or "miss"}')
    recall = sum(rank > 0 for rank in ranks) / len(queries)
    mrr = sum(1 / rank for rank in ranks if rank) / len(queries)
    print(f"Recall@5={recall:.3f}, MRR@5={mrr:.3f}")
    min_recall = float(os.getenv("VETT_RETRIEVAL_MIN_RECALL", "0.8"))
    min_mrr = float(os.getenv("VETT_RETRIEVAL_MIN_MRR", "0.65"))
    assert round(recall, 3) >= min_recall
    assert round(mrr, 3) >= min_mrr
