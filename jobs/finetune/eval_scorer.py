import argparse
import hashlib
import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path

import httpx

from schemas.scoring import ScoreDraft, ScoreRequest
from schemas.usage import ModelUsage, usage
from services.scorer_verdict.src.scoring import checked_draft, hosted_chat, local_chat, scoring_messages


def load_reviewed(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) < 60 or any(row.get("reviewed") is not True for row in rows):
        raise ValueError("The comparison needs at least 60 manually reviewed held-out rows.")
    if any(row.get("dataset_version") != "v2" for row in rows):
        raise ValueError("Use the refreshed v2 review sheet.")
    for row in rows:
        checked_draft(json.dumps(row["label"]), ScoreRequest.model_validate(row["request"]))
    return rows


def evaluate(rows: list[dict], generate: Callable[[list[dict[str, str]]], str], *, name: str = "",
             interval: float = 0) -> tuple[dict, list[dict]]:
    details = []
    previous = 0.0
    for index, row in enumerate(rows, 1):
        time.sleep(max(0, previous + interval - time.monotonic()))
        request = ScoreRequest.model_validate(row["request"])
        label = ScoreDraft.model_validate(row["label"])
        started = time.monotonic()
        previous = started
        report = {"idea_id": row["idea_id"], "dimension": request.dimension, "valid_json": False,
                  "all_citations_valid": False, "absolute_error": None,
                  "expected_abstention": label.score is None, "predicted_abstention": None}
        observed = ModelUsage()
        context = usage.set(observed)
        try:
            raw = generate(scoring_messages(request))
            draft = ScoreDraft.model_validate_json(raw, strict=True)
            report.update(valid_json=True, predicted_abstention=draft.score is None,
                          all_citations_valid=set(draft.evidence_ids) <= {item.evidence_id for item in request.evidence})
            if draft.score is not None and label.score is not None:
                report["absolute_error"] = abs(draft.score - label.score)
        except httpx.HTTPStatusError as exc:
            report["error"] = f"HTTP {exc.response.status_code}"
        except (ValueError, KeyError, httpx.HTTPError) as exc:
            report["error"] = type(exc).__name__
        finally:
            usage.reset(context)
        report["tokens_in"] = observed.tokens_in
        report["tokens_out"] = observed.tokens_out
        report["estimated_cost_usd"] = observed.cost_usd
        report["latency_ms"] = round((time.monotonic() - started) * 1000, 2)
        details.append(report)
        if name and (index % 12 == 0 or index == len(rows)):
            print(f"{name}: {index}/{len(rows)}", flush=True)
    errors = [item["absolute_error"] for item in details if item["absolute_error"] is not None]
    scored_rows = sum(not item["expected_abstention"] for item in details)
    matched_decisions = sum(item["predicted_abstention"] is item["expected_abstention"] for item in details)
    return {
        "rows": len(rows), "numeric_labels": scored_rows, "numeric_predictions": len(errors),
        "case_types": {name: sum(row["case_type"] == name for row in rows)
                       for name in sorted({row["case_type"] for row in rows})},
        "mae_valid_json": statistics.mean(errors) if errors else None,
        "within_1_pct": 100 * sum(error <= 1 for error in errors) / scored_rows if scored_rows else None,
        "score_or_abstain_pct": 100 * matched_decisions / len(rows),
        "valid_json_pct": 100 * sum(row["valid_json"] for row in details) / len(rows),
        "real_evidence_pct": 100 * sum(row["all_citations_valid"] for row in details) / len(rows),
        "mean_latency_ms": statistics.mean(item["latency_ms"] for item in details),
        "estimated_cost_usd": sum(item["estimated_cost_usd"] for item in details),
    }, details


def run(path: Path, output: Path, base: str, tuned: str, hosted_cost: float | None,
        variants_to_run: list[str] | None = None, cache: Path | None = None) -> None:
    rows = load_reviewed(path)
    schema = ScoreDraft.model_json_schema()
    variants = {
        "Base": lambda msgs: local_chat(msgs, schema, model=base),
        "Fine-Tuned": lambda msgs: local_chat(msgs, schema, model=tuned),
        "Hosted": hosted_chat,
    }
    metrics, details = {}, {}
    key = hashlib.sha256(path.read_bytes() + json.dumps(schema).encode()
                         + b"".join(json.dumps(scoring_messages(ScoreRequest.model_validate(row["request"]))).encode()
                                    for row in rows)).hexdigest()[:16]
    models = {"Base": base, "Fine-Tuned": tuned, "Hosted": "openai/gpt-oss-20b"}
    for name, generate in variants.items():
        cached = cache / f"{key}-{name}-{models[name].replace(':', '_').replace('/', '_')}.json" if cache else None
        if cached and cached.is_file():
            entry = json.loads(cached.read_text(encoding="utf-8"))
            metrics[name], details[name] = entry["metrics"], entry["rows"]
        elif variants_to_run is None or name in variants_to_run:
            print(f"Evaluating {name} ({len(rows)} rows)", flush=True)
            metrics[name], details[name] = evaluate(rows, generate, name=name, interval=10 if name == "Hosted" else 0)
            if cached:
                cached.parent.mkdir(parents=True, exist_ok=True)
                cached.write_text(json.dumps({"metrics": metrics[name], "rows": details[name]}, indent=2),
                                  encoding="utf-8")
        else:
            continue
        metrics[name]["cost_usd"] = (
            hosted_cost if hosted_cost is not None else metrics[name]["estimated_cost_usd"]
        ) if name == "Hosted" else 0
    if set(metrics) != set(variants):
        print("Saved completed evaluation stages. The comparison table needs all three models.", flush=True)
        return
    no_gain = next(
        ({"base": before, "fine_tuned": after}
         for before, after in zip(details["Base"], details["Fine-Tuned"])
         if before["absolute_error"] is not None and (
             after["absolute_error"] is None or after["absolute_error"] >= before["absolute_error"]
         )), None,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"metrics": metrics, "no_improvement_case": no_gain, "rows": details},
                                 indent=2), encoding="utf-8")
    table = [
        "| Model | MAE (numeric pairs) | Within 1 | Score or abstain | Valid JSON | Valid citations | Mean latency | Cost USD |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, row in metrics.items():
        mae = f'{row["mae_valid_json"]:.3f}' if row["mae_valid_json"] is not None else "n/a"
        within = f'{row["within_1_pct"]:.1f}%' if row["within_1_pct"] is not None else "n/a"
        cost = f'{row["cost_usd"]:.4f}' if row["cost_usd"] is not None else "unmeasured"
        table.append(f'| {name} | {mae} | {within} | {row["score_or_abstain_pct"]:.1f}% | '
                     f'{row["valid_json_pct"]:.1f}% | {row["real_evidence_pct"]:.1f}% | '
                     f'{row["mean_latency_ms"]:.1f} ms | {cost} |')
    print("\n".join(table))
    notes = [
        f"All three models were evaluated on {len(rows)} human-reviewed held-out rows.",
        "Valid citations are supplied evidence IDs. The held-out set includes labeled hypothetical practice findings.",
        "Cost shows estimated hosted API charges. Local electricity is excluded.",
    ]
    if no_gain:
        before, after = no_gain["base"], no_gain["fine_tuned"]
        tuned_error = (f"Fine-tuned absolute error was {after['absolute_error']}."
                       if after["absolute_error"] is not None else "The fine-tuned model gave no valid numeric score.")
        notes.append(f"No improvement on `{before['idea_id']}`, `{before['dimension']}`. "
                     f"Base absolute error was {before['absolute_error']}. {tuned_error}")
    output.with_suffix(".md").write_text(
        "\n".join(["# Scorer comparison", "", *table, "", *notes]) + "\n", encoding="utf-8",
    )
    print("No-improvement case:", json.dumps(no_gain))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("eval/scorer/comparison.json"))
    parser.add_argument("--base", default="llama3.2:3b")
    parser.add_argument("--tuned", default="vett-llama3.2:3b")
    parser.add_argument("--hosted-cost-usd", type=float)
    parser.add_argument("--only", choices=["Base", "Fine-Tuned", "Hosted"], action="append")
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    run(args.test, args.out, args.base, args.tuned, args.hosted_cost_usd, args.only, args.cache)
