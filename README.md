# Vett

Vett is a CS4032 semester project that helps students discover software ideas and validate them against evidence, their available time, and their learning goals.

## Data and retrieval

Use Python 3.12 with uv. Start Ollama on Windows with `nomic-embed-text` available. Copy `.env.example` to `.env` if you have not done so, and add the optional GitHub token there.

```powershell
uv sync --locked
uv run --env-file .env python -m services.scouts_tools.src.ingest
```

The ingestion command writes `data/cards_snapshot.jsonl`. Set `KB_URL` to push cards to a running knowledge base, and use `--offline` to replay the existing snapshot.

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
$env:CHROMA_PERSIST_DIR = 'data/kb'
uv run uvicorn services.kb_analyst.src.app:app --port 8000
```

Build the images from the repository root with `docker build -f services/scouts_tools/Dockerfile -t vett-scouts .` and `docker build -f services/kb_analyst/Dockerfile -t vett-kb .`. Set `OLLAMA_BASE_URL=http://host.docker.internal:11434` for container access to Windows Ollama. The scouts image bundles the snapshot. Send `{"offline":true}` to `POST /ingest` to replay it into the service identified by `KB_URL`.

## Retrieval evaluation

The gate runs 20 known-item queries against the full snapshot through Ollama, Chroma, and SQLite. Hosted CI requires Recall@5 of 1.000 and MRR@5 of 0.950 with the pinned runtime and embedding digest. The local test defaults to floors of 0.80 and 0.65. A dedicated local index saves embedding time on subsequent runs.

The Phase 1 snapshot contains 1,774 cards across Hacker News (120), GitHub (304), and the YC directory mirror (1,350). The local run recorded Recall@5 of 1.00 and MRR@5 of 0.95.

```powershell
$env:OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
$env:VETT_EVAL_INDEX = 'data/kb/retrieval'
uv run --locked pytest -q -s eval/retrieval
```

## Scoring and agent workflows

- `scorer-verdict` serves `POST /score`, `POST /verdict`, and `POST /whatif`. Scoring uses Ollama and can fall back through `scouts-tools` to the configured Groq project. Verdicts use the Python engine and `config/verdict_rules.yaml`.
- `agents-orch` starts Discover and Validate at `POST /workflows/discover` and `POST /workflows/validate`. Read progress from `GET /workflows/{run_id}/events`, send answers or approvals to `POST /workflows/resume/{run_id}`, and use `POST /workflows/challenge` for a completed idea. Discover requests approval for the higher budget when using the default profile request. The orchestrator holds active state in process. The gateway persists ownership, completed history and delivered events in PostgreSQL.
- Start the services with their documented URLs in `.env`. The agent records traces to `AGENTOPS_URL` or the fallback JSONL file specified by `TRACE_BUFFER_PATH`. The gateway can read finished verdicts from `GET /workflows/{run_id}`.
- Run the offline verdict and replay tests with `uv run --locked pytest -q jobs/evaluation`.
- Follow [COLAB.md](jobs/finetune/COLAB.md) for manual label review and QLoRA training.

## Run with Docker Compose

Start Windows Ollama before launching the services. From the repo root in PowerShell, start the core services and seed the KB with the bundled snapshot.

```powershell
docker compose up -d --build --wait
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/ingest -ContentType 'application/json' -Body '{"offline":true}' -TimeoutSec 360
```

For all seven services, initialize the ignored local `.env` with the Vett PostgreSQL DSN, JWT secret and separate AgenticOps ingestion and operator credentials. After startup and seeding, use the UI at `http://127.0.0.1:8501` and the operator dashboard at `http://127.0.0.1:8013/dashboard`. The [Phase 2 runbook](docs/member2/PHASE2.md) covers setup, detached verification, trace backfill and replay.

```powershell
& .\scripts\member2\Initialize-Phase2Env.ps1
docker compose --profile integration up -d --build --wait
```

The Streamlit service reads `GATEWAY_URL` at runtime and serves `/health` and `/ready` on port 8501. The [UI tests](jobs/evaluation/test_ui.py) exercise the gateway payloads. Verdict calibration uses [separate idea and profile cases](eval/calibration_ideas.jsonl) and human verdict labels. Run `uv run --locked python -m jobs.evaluation.tune_verdict` after saving the approved inputs to `eval/labelled_ideas.jsonl`.

## Pull requests and local Kubernetes

Open feature PRs against `dev`. GitHub Actions runs Ruff, mypy, offline tests, the live 20-query retrieval gate, image builds and critical Trivy scans, and Kubernetes manifest validation. See the [GitHub verification guide](docs/member2/GITHUB.md) for the required checks, peer review and evidence steps.

On Windows with Docker Desktop running in Linux-container mode, launch the Kind and Calico foundation from the repo root. The runner uses a project-specific kubeconfig, exposes the local image registry on port 5001, and records results under the ignored `.artifacts/member2/` directory.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase1.ps1 -Mode Cluster
```

See the [local platform runbook](docs/member2/PLATFORM.md) for prerequisites, monitoring, and the retrieval check.

For the seven-service deployment on the existing Vett Kind cluster, use the Phase 3 runner. It prepares the local platform, deploys the workloads through loopback ingress, and runs acceptance and the evaluation Job. The Jenkins rehearsal and GitHub SCM delivery procedures, operational recovery, and evidence locations are in the [Kubernetes and Jenkins runbook](docs/member2/PHASE3.md).

Sources include the official [Hacker News Firebase API](https://github.com/HackerNews/API), [GitHub REST repository search](https://docs.github.com/en/rest/search/search#search-repositories), and the [YC OSS public directory mirror](https://github.com/yc-oss/api).
