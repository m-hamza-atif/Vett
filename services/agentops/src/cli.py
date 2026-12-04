import argparse
import json
import sys
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from schemas import TraceRecord
from .app import STEP
from .replay import replay
from .store import Traces


def backfill(store: Traces, paths: list[Path]) -> int:
    counts = {"inserted": 0, "duplicates": 0, "invalid": 0}
    for path in paths:
        with path.open(encoding="utf-8") as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    record = TraceRecord.model_validate_json(line)
                    UUID(record.run_id)
                    if not STEP.fullmatch(record.step_id):
                        raise ValueError("Invalid step ID")
                except (ValueError, ValidationError):
                    print(f"{path.name}:{number}: invalid trace record", file=sys.stderr)
                    counts["invalid"] += 1
                    continue
                counts["inserted" if store.ingest(record) else "duplicates"] += 1
    print(json.dumps(counts))
    return 1 if counts["invalid"] else 0


def main() -> int:
    cli = argparse.ArgumentParser(description="Vett AgenticOps maintenance")
    commands = cli.add_subparsers(dest="operation", required=True)
    commands.add_parser("backfill").add_argument("path", nargs="+", type=Path)
    commands.add_parser("replay").add_argument("run_id", type=UUID)
    commands.add_parser("repair")
    args = cli.parse_args()
    store = Traces()
    store.migrate()
    if args.operation == "backfill":
        return backfill(store, args.path)
    if args.operation == "repair":
        store.repair()
        return 0
    result = replay(store.list(args.run_id))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "reproduced" else 1


if __name__ == "__main__":
    sys.exit(main())
