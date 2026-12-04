import hashlib
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from schemas import IdeaCard
from services.agents_orch.src.guardrails import INSTRUCTIONS
from .store import Traces


def report(store: Traces) -> dict[str, Any]:
    with store.connect() as db:
        agents = db.execute(
            """SELECT record->>'agent' AS name,count(*) AS calls,
                      count(*) FILTER(WHERE record->>'error' IS NOT NULL) AS errors,
                      avg((record->>'latency_ms')::float) AS latency_ms,
                      sum((record->>'tokens_in')::bigint) AS tokens_in,
                      sum((record->>'tokens_out')::bigint) AS tokens_out,
                      sum((record->>'cost_usd')::float) AS cost_usd
               FROM traces_index WHERE record->>'kind' <> 'decision' GROUP BY 1 ORDER BY 1"""
        ).fetchall()
        tools = db.execute(
            """SELECT record->>'tool' AS name,count(*) AS calls,
                      count(*) FILTER(WHERE record->>'error' IS NOT NULL) AS errors
               FROM traces_index WHERE record->>'kind' <> 'decision' AND record->>'tool' IS NOT NULL
               GROUP BY 1 ORDER BY 1"""
        ).fetchall()
        outcomes = db.execute("SELECT status,count(*) AS count FROM runs GROUP BY status").fetchall()
        approvals = db.execute(
            "SELECT approved,count(*) AS count FROM approvals WHERE delivered GROUP BY approved"
        ).fetchall()
        counts = db.execute(
            """SELECT
                   count(*) FILTER(WHERE record->>'tool'='search' AND record->>'error' IS NULL) AS searches,
                   count(*) FILTER(WHERE record->>'tool'='search' AND (record->>'cache_hit')::boolean) AS hits,
                   count(*) FILTER(WHERE record->>'tool'='score') AS score_calls,
                   count(*) FILTER(WHERE record->>'tool'='score' AND record->>'model'=%s) AS fallbacks,
                   count(*) FILTER(WHERE record->>'tool'='input_blocked') AS input_blocks
               FROM traces_index""", (os.getenv("VETT_HOSTED_MODEL", "openai/gpt-oss-20b"),)
        ).fetchone()
        assert counts is not None
        costs = db.execute(
            """WITH finished AS (
                   SELECT t.run_id,(t.record->'input'->>'last_step')::integer AS last_step,
                          jsonb_array_length(t.record->'output'->'verdicts') AS verdicts
                   FROM traces_index t WHERE t.record->>'tool'='workflow_finished'
                       AND t.record->'output'->>'status'='complete'
                       AND t.record->'input'->>'last_step' ~ '^[0-9]{1,5}$'
                       AND jsonb_typeof(t.record->'output'->'verdicts')='array'
               ), observed AS (
                   SELECT f.run_id,f.verdicts,sum((t.record->>'cost_usd')::float) AS cost
                   FROM finished f JOIN traces_index t ON t.run_id=f.run_id
                     AND CASE WHEN t.step_id ~ '^[0-9]{1,5}$' THEN t.step_id::integer END BETWEEN 1 AND f.last_step
                   WHERE f.verdicts>0 GROUP BY f.run_id,f.verdicts,f.last_step HAVING count(*)=f.last_step
               ) SELECT sum(cost)/NULLIF(sum(verdicts),0) AS cost_per_verdict FROM observed"""
        ).fetchone()
        quotes = db.execute(
            """SELECT item->>'quote' AS quote FROM traces_index t CROSS JOIN LATERAL jsonb_array_elements(
                   CASE WHEN jsonb_typeof(t.record->'output'->'result')='array'
                        THEN t.record->'output'->'result' ELSE '[]'::jsonb END
               ) item WHERE t.record->>'tool'='search' AND item->>'quote' IS NOT NULL"""
        )
        blocked_evidence = sum(bool(INSTRUCTIONS.search(item["quote"])) for item in quotes)
    decisions = {"approved" if row["approved"] else "declined": row["count"] for row in approvals}
    return {
        "runs": {row["status"]: row["count"] for row in outcomes},
        "agents": agents, "tools": tools,
        "tokens_in": sum(row["tokens_in"] for row in agents) if agents else None,
        "tokens_out": sum(row["tokens_out"] for row in agents) if agents else None,
        "cost_per_verdict_usd": costs["cost_per_verdict"] if costs else None,
        "cache_hits": counts["hits"],
        "retrieval_samples": counts["searches"],
        "cache_hit_rate": counts["hits"] / counts["searches"] if counts["searches"] else None,
        "model_fallbacks": counts["fallbacks"] if counts["score_calls"] else None,
        "approvals": decisions,
        "blocked_inputs": counts["input_blocks"],
        "blocked_evidence": blocked_evidence,
    }


def prometheus(stats: dict[str, Any]) -> str:
    lines = []

    def metric(name: str, value: int | float | None, **labels: str) -> None:
        if value is not None:
            suffix = "{" + ",".join(f"{key}={json.dumps(val, ensure_ascii=False)}"
                                    for key, val in labels.items()) + "}" if labels else ""
            lines.append(f"vett_ops_{name}{suffix} {value}")

    for key in ("tokens_in", "tokens_out", "cost_per_verdict_usd", "cache_hits", "retrieval_samples",
                "cache_hit_rate", "model_fallbacks", "blocked_inputs", "blocked_evidence"):
        metric(key, stats[key])
    for status, count in stats["runs"].items():
        metric("runs", count, status=status)
    for decision, count in stats["approvals"].items():
        metric("budget_decisions", count, decision=decision)
    for agent in stats["agents"]:
        for key in ("calls", "errors", "latency_ms", "tokens_in", "tokens_out", "cost_usd"):
            metric(f"agent_{key}", agent[key], agent=agent["name"])
    for tool in stats["tools"]:
        metric("tool_calls", tool["calls"], tool=tool["name"])
        metric("tool_errors", tool["errors"], tool=tool["name"])
    return "\n".join(lines) + "\n"


@lru_cache(maxsize=2)
def snapshot(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    cards = [IdeaCard.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    niches: Counter[str] = Counter()
    for card in cards:
        tags = card.niche_tags or [word for word in re.findall(r"\w+", card.name.lower()) if len(word) >= 5][:1]
        niches.update(tag.casefold().replace("-", " ") for tag in set(tags))
    coverage = {"cards": len(cards), "by_source": dict(Counter(card.source for card in cards)),
                "freshest_fetch": max((card.fetched_at.isoformat() for card in cards), default=None),
                "latest_publication": max((card.published_at.isoformat() for card in cards if card.published_at),
                                          default=None)}
    return {"coverage": coverage, "niches": dict(niches)}, "bundled snapshot sha256:" + hashlib.sha256(raw).hexdigest()


def shares(before: dict[str, int], after: dict[str, int], before_total: int,
           after_total: int) -> dict[str, float] | None:
    if before_total == 0 or after_total == 0:
        return None
    return {key: round(100 * (after.get(key, 0) / after_total - before.get(key, 0) / before_total), 4)
            for key in sorted(before.keys() | after.keys())}


def verdict_drift(store: Traces) -> dict[str, Any]:
    minimum = 10
    with store.connect() as db:
        initial = db.execute(
            """SELECT label,created_at FROM verdicts ORDER BY created_at,user_id,idea_id,version LIMIT %s""",
            (minimum,),
        ).fetchall()
        later = db.execute(
            """SELECT count(*) AS count,label,min(created_at) AS first,max(created_at) AS last FROM
                   (SELECT label,created_at FROM verdicts ORDER BY created_at,user_id,idea_id,version OFFSET %s) samples
               GROUP BY label""", (minimum,),
        ).fetchall()
    if len(initial) < minimum:
        return {"status": "insufficient_data", "minimum_per_window": minimum, "observed": len(initial)}
    baseline = store.baseline("verdicts", {
        "distribution": dict(Counter(row["label"] for row in initial)), "count": len(initial),
        "first": initial[0]["created_at"].isoformat(), "last": initial[-1]["created_at"].isoformat(),
    }, "first ten persisted verdict versions ordered by creation time and primary key")
    observed = sum(row["count"] for row in later)
    current = {row["label"]: row["count"] for row in later}
    return {"status": "measured" if observed >= minimum else "insufficient_data",
            "minimum_per_window": minimum, "baseline": baseline,
            "current": {"count": observed, "distribution": current,
                        "first": min((row["first"] for row in later), default=None),
                        "last": max((row["last"] for row in later), default=None)},
            "delta_percentage_points": shares(baseline["payload"]["distribution"], current, minimum, observed)
            if observed >= minimum else None}


def drift(store: Traces, kb: str, client: httpx.Client, path: Path) -> dict[str, Any]:
    observed = datetime.now(UTC)
    baseline = None
    result: dict[str, Any] = {"observed_at": observed, "verdicts": verdict_drift(store)}
    try:
        payload, provenance = snapshot(path)
        baseline = store.baseline("kb", payload, provenance)
        coverage_reply = client.get(kb + "/coverage", timeout=10)
        coverage_reply.raise_for_status()
        niche_reply = client.get(kb + "/niches", timeout=15)
        niche_reply.raise_for_status()
        coverage = coverage_reply.json()
        labels = {item["niche"]: int(item["cards"]) for item in niche_reply.json()}
        count = int(coverage["cards"])
        old = baseline["payload"]
        dates = {}
        for key in ("freshest_fetch", "latest_publication"):
            date = coverage.get(key)
            dates[key + "_age_days"] = round((observed - datetime.fromisoformat(date)).total_seconds() / 86400, 2) \
                if date else None
        result["kb"] = {"status": "measured" if count else "insufficient_data", "baseline": baseline,
                        "current": {"coverage": coverage, "niches": labels, **dates},
                        "card_count_delta": count - old["coverage"]["cards"],
                        "niche_delta_percentage_points": shares(old["niches"], labels, old["coverage"]["cards"], count),
                        "source_delta_percentage_points": shares(old["coverage"]["by_source"], coverage["by_source"],
                                                                 old["coverage"]["cards"], count)}
    except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
        result["kb"] = {"status": "unavailable", "baseline": baseline}
    return result
