import re
import sqlite3
import threading
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

import chromadb
import httpx
from chromadb.api.types import PyEmbeddings, Where
from chromadb.config import Settings
from pydantic import AwareDatetime, BaseModel, Field

from schemas import EvidenceItem, IdeaCard

TOKEN = re.compile(r"\w+", re.UNICODE)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    source: str | None = None
    niche: str | None = None
    date_from: AwareDatetime | None = None
    date_to: AwareDatetime | None = None
    limit: int = Field(default=10, ge=1, le=50)


def chunks(card: IdeaCard) -> list[str]:
    words = card.text.split()
    return [" ".join(words[start:start + 160]) for start in range(0, len(words), 140)]


class KnowledgeBase:
    def __init__(self, directory: Path, ollama_url: str, embed_model: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(directory / "cards.sqlite", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS cards (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS catalog_revision (id INTEGER PRIMARY KEY CHECK (id = 1), token TEXT);
            INSERT OR IGNORE INTO catalog_revision VALUES (1, lower(hex(randomblob(16))));
            CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(
                evidence_id UNINDEXED, card_id UNINDEXED, text
            );
        """)
        self.lock = threading.RLock()
        client = chromadb.PersistentClient(
            path=str(directory / "chroma"), settings=Settings(anonymized_telemetry=False)
        )
        self.vectors = client.get_or_create_collection(
            "vett_cards", embedding_function=None, metadata={"embed_model": embed_model},
            configuration={"hnsw": {"space": "cosine"}},
        )
        if (self.vectors.metadata or {}).get("embed_model") != embed_model:
            raise ValueError("Embedding model changed. Use a new persistence directory.")
        self.ollama_url = ollama_url.rstrip("/")
        self.embed_model = embed_model

    def embed(self, texts: list[str]) -> PyEmbeddings:
        with httpx.Client(timeout=240, trust_env=False) as client:
            response = client.post(f"{self.ollama_url}/api/embed",
                                   json={"model": self.embed_model, "input": texts})
            response.raise_for_status()
        values: PyEmbeddings = response.json()["embeddings"]
        if len(values) != len(texts) or any(not value for value in values):
            raise ValueError("Embedding server returned invalid results")
        return values

    def upsert(self, cards: list[IdeaCard]) -> int:
        with self.lock, self.db:
            unique = {card.id: card for card in cards}
            records = {card.id: card.model_dump_json() for card in unique.values()}
            changed = []
            for card_id, payload in records.items():
                old = self.db.execute("SELECT payload FROM cards WHERE id = ?", (card_id,)).fetchone()
                if old is None or old["payload"] != payload:
                    changed.append(unique[card_id])
            entries = [(f"{card.id}#c{index}", card.id, text)
                       for card in changed for index, text in enumerate(chunks(card))]
            if entries:
                ids, _, texts = zip(*entries)
                embeddings = self.embed(list(texts))
                self.vectors.upsert(
                    ids=list(ids), embeddings=embeddings,
                    metadatas=[{"card_id": entry[1]} for entry in entries],
                )
            next_ids = {item[0] for item in entries}
            for card in changed:
                previous = self.vectors.get(where={"card_id": card.id}, include=[])["ids"]
                stale = [key for key in previous if key not in next_ids]
                if stale:
                    self.vectors.delete(ids=stale)
                self.db.execute("DELETE FROM terms WHERE card_id = ?", (card.id,))
                self.db.execute("INSERT OR REPLACE INTO cards VALUES (?, ?)", (card.id, records[card.id]))
            self.db.executemany("INSERT INTO terms VALUES (?, ?, ?)", entries)
            if changed:
                self.db.execute("UPDATE catalog_revision SET token=lower(hex(randomblob(16))) WHERE id=1")
        return len(changed)

    def revision(self) -> str:
        with self.lock:
            return str(self.db.execute("SELECT token FROM catalog_revision WHERE id=1").fetchone()["token"])

    def cards(self) -> list[IdeaCard]:
        with self.lock:
            return [IdeaCard.model_validate_json(row["payload"])
                    for row in self.db.execute("SELECT payload FROM cards ORDER BY id")]

    def search(self, request: SearchRequest) -> list[EvidenceItem]:
        query_terms = set(TOKEN.findall(request.query.lower()))
        if not query_terms:
            return []
        lexical_query = " OR ".join(f'"{term}"' for term in sorted(query_terms))
        with self.lock:
            all_cards = self.cards()
            cards = {card.id: card for card in all_cards if matches(card, request)}
            if not cards:
                return []
            lexical = self.db.execute(
                "SELECT evidence_id, card_id FROM terms WHERE terms MATCH ? ORDER BY bm25(terms)",
                (lexical_query,),
            )
            lexical_ids = [row["evidence_id"] for row in lexical if row["card_id"] in cards][:100]
            filters = cast(Where, {"card_id": {"$in": list(cards)}}) if len(cards) < len(all_cards) else None
            dense = self.vectors.query(query_embeddings=self.embed([request.query]), n_results=100,
                                       where=filters, include=["metadatas"])
            dense_ids = dense["ids"][0]
            rank: dict[str, float] = defaultdict(float)
            for candidates in (dense_ids, lexical_ids):
                for position, candidate in enumerate(candidates, 1):
                    rank[candidate] += 1 / (30 + position)
            results = []
            for evidence_id, rrf in rank.items():
                row = self.db.execute(
                    "SELECT card_id, text FROM terms WHERE evidence_id = ?", (evidence_id,)
                ).fetchone()
                if row is not None and row["card_id"] in cards:
                    overlap = len(query_terms.intersection(TOKEN.findall(row["text"].lower())))
                    results.append((rrf + 0.025 * overlap / len(query_terms), evidence_id, row))
            results.sort(key=lambda result: (-result[0], result[1]))
            return [EvidenceItem(evidence_id=key, card_id=row["card_id"], quote=row["text"],
                                 source=cards[row["card_id"]].source, url=cards[row["card_id"]].url,
                                 retrieved_at=datetime.now(UTC))
                    for _, key, row in results[:request.limit]]


def matches(card: IdeaCard, filters: SearchRequest) -> bool:
    if filters.source and card.source != filters.source:
        return False
    if filters.niche and filters.niche.casefold() not in {tag.casefold() for tag in card.niche_tags}:
        return False
    if filters.date_from and (card.published_at is None or card.published_at < filters.date_from):
        return False
    return not filters.date_to or (card.published_at is not None and card.published_at <= filters.date_to)


def coverage(cards: list[IdeaCard]) -> dict[str, object]:
    return {
        "cards": len(cards),
        "by_source": dict(Counter(card.source for card in cards)),
        "freshest_fetch": max((card.fetched_at for card in cards), default=None),
        "latest_publication": max((card.published_at for card in cards if card.published_at), default=None),
        "undated": sum(card.published_at is None for card in cards),
    }


def niches(cards: list[IdeaCard]) -> list[dict[str, object]]:
    groups: dict[str, list[IdeaCard]] = defaultdict(list)
    for card in cards:
        tags = card.niche_tags or [term for term in TOKEN.findall(card.name.lower()) if len(term) >= 5][:1]
        for tag in set(tags):
            groups[tag.casefold().replace("-", " ")].append(card)
    end = max((card.published_at for card in cards if card.published_at), default=datetime.now(UTC))
    month = end.replace(day=1)
    months = []
    for _ in range(12):
        months.append(month.strftime("%Y-%m"))
        month = (month - timedelta(days=1)).replace(day=1)
    months.reverse()
    output = []
    for name, members in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        counts = Counter(card.published_at.strftime("%Y-%m") for card in members if card.published_at)
        series = {month_key: counts[month_key] for month_key in months}
        recent = sum(series[key] for key in months[-3:])
        prior = sum(series[key] for key in months[-6:-3])
        trend = "rising" if recent >= max(3, prior * 1.5) else "saturated" if prior >= 8 and len(members) >= 20 else "flat"
        gaps = [
            {"claim": "Source mentions an unmet need or manual workaround",
             "evidence_id": f"{card.id}#c{index}", "quote": text}
            for card in members for index, text in enumerate(chunks(card))
            if re.search(r"\b(?:workaround|manually|lack of|struggle|pain point)\b", text, re.I)
        ][:5]
        output.append({"niche": name, "cards": len(members), "monthly": series, "trend": trend, "gaps": gaps})
    return output
