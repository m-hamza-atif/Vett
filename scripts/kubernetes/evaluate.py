"""Gate fresh retrieval and deterministic workflow replay in the evaluation Job."""

import json
import os
import sys
from urllib.request import urlopen


def main():
    base = os.environ["OLLAMA_BASE_URL"].rstrip("/")
    with urlopen(base + "/api/version", timeout=5) as response:
        version = json.load(response)["version"]
    with urlopen(base + "/api/tags", timeout=5) as response:
        models = {item["name"]: item["digest"] for item in json.load(response)["models"]}
    digest = models.get("nomic-embed-text:latest")
    print(json.dumps({"ollama_version": version, "embedding_digest": digest}), flush=True)
    if version != "0.32.4" or digest != "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f":
        raise SystemExit("Ollama release and embedding digest must match the stored retrieval baseline")
    os.execv(sys.executable, [sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider",
                            "--confcutdir=/app", "eval/retrieval", "jobs/evaluation/test_agent_replay.py",
                            "jobs/evaluation/test_verdict.py"])


if __name__ == "__main__":
    main()
