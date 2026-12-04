"""Shared command and evidence handling for the local Vett cluster."""

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[2]
NAMESPACE = "idea-validator"
SERVICES = ("ui", "gateway-data", "scouts-tools", "kb-analyst", "agents-orch", "scorer-verdict", "agentops")
REGISTRY = "localhost:5001/vett"


def now() -> str:
    return datetime.now(ZoneInfo("Asia/Karachi")).isoformat()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def run(*command: str, data: str | None = None, capture: bool = False,
        check: bool = True, quiet: bool = False) -> subprocess.CompletedProcess:
    if not quiet:
        print(f"[{now()}] {subprocess.list2cmdline(command)}", flush=True)
    return subprocess.run(command, input=data, capture_output=capture, check=check, cwd=ROOT,
                          encoding="utf-8", errors="replace")


def kubectl(*command: str, namespace: str | None = NAMESPACE, **options) -> subprocess.CompletedProcess:
    prefix = ("-n", namespace) if namespace else ()
    return run("kubectl", *prefix, *command, **options)


def object_json(*command: str, **options) -> dict:
    return json.loads(kubectl(*command, "-o", "json", capture=True, **options).stdout)


def capture_command(path: Path, *command: str, namespace: str | None = NAMESPACE) -> dict:
    started = now()
    result = kubectl(*command, namespace=namespace, capture=True, check=False)
    observation = {
        "command": list(result.args), "started_at": started, "completed_at": now(),
        "exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
    }
    write_json(path, observation)
    return observation
