import argparse
import logging
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode, urlsplit

import httpx
from pydantic import HttpUrl

from schemas import IdeaCard

from .outbound import Outbound

HN = "https://hacker-news.firebaseio.com/v0"
GH = "https://api.github.com/search/repositories"
YC = "https://yc-oss.github.io/api/companies/all.json"
SNAPSHOT = Path("data/cards_snapshot.jsonl")
LOG = logging.getLogger(__name__)


def card(source: str, key: object, name: str, summary: str, url: str, now: datetime,
         published: datetime | None, tags: list[str], text: str = "") -> IdeaCard:
    return IdeaCard(
        id=f"{source}-{key}", name=name, summary=summary, problem="", customer="",
        niche_tags=tags, stage="launched", funding_usd=None, source=source,
        url=HttpUrl(url), published_at=published, fetched_at=now, text=f"{name}. {summary} {text}".strip(),
    )


def hn_cards(tool: Outbound, now: datetime) -> Iterator[IdeaCard]:
    ids = cast(list[int], tool.fetch(f"{HN}/showstories.json"))
    for key in ids:
        try:
            row = cast(dict[str, Any] | None, tool.fetch(f"{HN}/item/{key}.json"))
        except httpx.HTTPError:
            LOG.warning("Could not fetch HN item %s", key)
            continue
        if not row or row.get("deleted") or row.get("dead") or not row.get("title"):
            continue
        title = row["title"].removeprefix("Show HN: ")
        yield card("hn", key, title, row.get("text") or title,
                   f"https://news.ycombinator.com/item?id={key}", now,
                   datetime.fromtimestamp(row["time"], UTC), [])


def github_cards(tool: Outbound, now: datetime) -> Iterator[IdeaCard]:
    for topic in ("developer-tools", "productivity", "education", "data-visualization", "accessibility"):
        query = urlencode({"q": f"topic:{topic} is:public fork:false stars:>=10",
                           "sort": "stars", "per_page": 100})
        result = cast(dict[str, Any], tool.fetch(f"{GH}?{query}", authenticated=True))
        for row in result["items"]:
            if row.get("description") and not row.get("archived"):
                yield card("github", row["id"], row["name"], row["description"],
                           row["html_url"], now, datetime.fromisoformat(row["created_at"]),
                           row.get("topics") or [topic])


def yc_cards(tool: Outbound, now: datetime) -> Iterator[IdeaCard]:
    rows = cast(list[dict[str, Any]], tool.fetch(YC))
    ordered = sorted(rows, key=lambda row: (not row.get("top_company", False), -row["id"]))
    for row in ordered:
        if not row.get("name") or not row.get("one_liner") or not row.get("url"):
            continue
        launched = row.get("launched_at")
        yield card("yc", row["id"], row["name"], row["one_liner"], row["url"], now,
                   datetime.fromtimestamp(launched, UTC) if isinstance(launched, int) and launched > 0 else None,
                   row.get("tags") or [], row.get("long_description") or "")


def read_snapshot(path: Path) -> list[IdeaCard]:
    if not path.exists():
        return []
    return [IdeaCard.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def ingest(tool: Outbound, path: Path = SNAPSHOT, *, offline: bool = False) -> list[IdeaCard]:
    cards = {item.id: item for item in read_snapshot(path)}
    if offline:
        if not cards:
            raise ValueError("No offline snapshot found")
        return list(cards.values())
    now = datetime.now(UTC)
    for scout, limit in ((hn_cards, 120), (github_cards, 320), (yc_cards, 1350)):
        source_count = 0
        try:
            for item in scout(tool, now):
                previous = cards.get(item.id)
                if previous is None or previous.model_copy(update={"fetched_at": now}) != item:
                    cards[item.id] = item
                source_count += 1
                if source_count >= limit:
                    break
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            LOG.warning("%s stopped after %s records: %s", scout.__name__, source_count, exc)
        LOG.info("%s yielded %s records", scout.__name__, source_count)
    unique: dict[tuple[str, str], IdeaCard] = {}
    for item in cards.values():
        url = urlsplit(str(item.url))
        key = (url.netloc.lower(), url.path.rstrip("/") + ("?" + url.query if url.query else ""))
        unique.setdefault(key, item)
    if not unique:
        raise ValueError("No cards could be ingested")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as stream:
        for item in unique.values():
            stream.write(item.model_dump_json() + "\n")
    tmp.replace(path)
    return list(unique.values())


def push_cards(cards: list[IdeaCard], kb_url: str) -> None:
    with httpx.Client(timeout=300) as client:
        for offset in range(0, len(cards), 64):
            batch = [item.model_dump(mode="json") for item in cards[offset:offset + 64]]
            client.post(f"{kb_url.rstrip('/')}/cards/upsert", json=batch).raise_for_status()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    args = parser.parse_args()
    tool = Outbound(Path(os.getenv("SCOUTS_CACHE_DIR", "data/http_cache")), os.getenv("GITHUB_TOKEN", ""))
    try:
        cards = ingest(tool, args.snapshot, offline=args.offline)
        if kb_url := os.getenv("KB_URL"):
            push_cards(cards, kb_url)
        sources = sorted({item.source for item in cards})
        print(f"{len(cards)} cards across {len(sources)} sources: {sources}")
        if len(cards) < 1500 or len(sources) < 3:
            raise SystemExit("Snapshot does not meet the CS4032 coverage target")
    finally:
        tool.close()


if __name__ == "__main__":
    main()
