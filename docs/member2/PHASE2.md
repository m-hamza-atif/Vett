# Gateway, persistence and AgenticOps

From the repository root in PowerShell, with Docker Desktop in Linux-container mode, prepare the ignored local configuration. The initializer preserves populated settings and generates missing credentials for a fresh project. If an existing PostgreSQL volume uses a different password, restore its configuration before starting the stack.

```powershell
& .\scripts\member2\Initialize-Phase2Env.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase2.ps1 -Mode Images
```

Use the existing Ollama 0.32.4 runtime. The verification worker checks the installed `nomic-embed-text` digest and provisions the default `llama3.2:3b` only if absent. It uses the existing Compose project. For an empty KB, it calls the scouts ingestion endpoint with `{"offline":true}`. It checks the resulting 1,774-card totals by source.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase2.ps1 -Mode Verify
```

Start Verify once Images has passed. For an already built and seeded stack, reopen it with `docker compose --profile integration up --no-build -d --wait`. UI, gateway, scouts ingestion and AgenticOps default to loopback ports 8501, 8012, 8010 and 8013. PostgreSQL and Redis stay on the Compose network during normal use. The regression stage temporarily publishes each on a random loopback port and uses an isolated PostgreSQL schema and Redis database 14.

## Gateway and persistence

- Student passwords use salted scrypt. JWTs expire after eight hours and validate issuer, audience and identity. Profile and ownership queries use the verified JWT subject. Public requests for an unowned run or idea receive 404.
- Both services apply the same numbered SQL migrations under a PostgreSQL advisory lock. The gateway reserves run ownership before calling the orchestrator. It reconciles unfinished runs in the background, including workflows completed while no browser is connected. PostgreSQL records raw workflow status, complete verdicts and evidence, dimension scores, answers and approval delivery outcomes.
- PostgreSQL allocates what-if versions under the idea row lock. Reserved versions can have gaps when a run fails. Challenge versions are mapped from the upstream run version to the next stored idea version. The same run and upstream version cannot be inserted twice. A completed run's stored context and history survive service restarts. The orchestrator remains a single replica. Active workflows and challenge context are lost if that process restarts.
- SSE streams upstream progress as it arrives. A reconnect supplies `after` or `Last-Event-ID`; when both are present the gateway uses the larger offset. It archives delivered events, and PostgreSQL makes terminal persistence idempotent across multiple subscribers. If the orchestrator is gone, subscribers can read previously archived frames and the durable terminal status.
- History receipts cache for 10 minutes and retain their original verdict inputs and rubric. The current profile revision, owner and immutable verdict version namespace cached receipts. Retrieval caches for 3 minutes by authenticated profile and version, query, rubric, embedding configuration and the current KB catalog revision. A profile update, changed what-if query or KB upsert selects a new key. When retrieval settings change, bump `VETT_CACHE_REVISION` in `.env` and recreate the gateway and orchestrator containers. Compose forwards it to both, and forwards `VETT_RUBRIC_VERSION` to the orchestrator. Redis also enforces per-account and authentication request limits.
- Public UI payloads are preserved. `cache_hit` is additive on history and comparison entries. Internal additions are `X-Vett-Run-ID`, `WorkflowRequest.profile_version`, the KB `/revision` endpoint and AgenticOps bearer credentials. Streamlit gives a challenge request a longer timeout for local inference. These are the cross-service changes for Hamza to review.

## AgenticOps and recovery

Trace writes use `AGENTOPS_TOKEN`. Operators use the distinct `AGENTOPS_OPERATOR_TOKEN` for traces, replay, metrics and drift. For the browser dashboard, use username `ops` and the operator token as the password. Load the token from the ignored local configuration into the terminal without printing it. The dashboard and API are for operators with access to all traces. Student accounts use the gateway for their own workflow activity.

```powershell
$ops = @{ Authorization = "Bearer $env:AGENTOPS_OPERATOR_TOKEN" }
Invoke-RestMethod -Headers $ops "http://127.0.0.1:8013/runs/$runId/trace"
Invoke-RestMethod -Method Post -Headers $ops "http://127.0.0.1:8013/replay/$runId"
Invoke-RestMethod -Headers $ops http://127.0.0.1:8013/drift
docker compose --profile integration exec -T agentops python -m services.agentops.src.cli replay $runId
docker compose --profile integration exec -T agentops python -m services.agentops.src.cli backfill /app/fallback/traces/fallback.jsonl
```

PostgreSQL deduplicates traces by run and step. AgenticOps recreates each numbered-step JSONL projection atomically under a per-run lock, and retries pending projections after partial failures. The CLI backfills the orchestrator's read-only mounted fallback file and reports duplicates and invalid rows. Recognizable credentials are filtered before writing trace records. Keep trace and fallback volume access restricted because idea text, profiles and source excerpts can contain private information.

Replay runs the same workflow logic and guardrails with recorded search, niche, model and scorer outputs. It recomputes the deterministic verdict and checks the recorded outcomes and version metadata. Incomplete or inconsistent recordings are reported explicitly. Redacted inputs are disclosed. This replay verifies downstream behavior from recorded responses and errors. It cannot reproduce raw model retry exchanges that occur inside the scorer, which remain covered by the existing behavioral fixtures.

Drift uses KB `/coverage` and `/niches` against the persisted, hashed snapshot baseline. Run the drift endpoint after ingestion. Verdict drift compares the first ten persisted versions with later versions once each window has at least ten. The dashboard shows observed trace cost, latency, tokens, search cache hits, hosted scorer fallbacks, budget decisions, blocked inputs and tool errors. Cost per verdict uses complete traces for completed workflows. Missing samples appear as unavailable.

## Monitor, recover and verify

Replace the example value with the operation ID returned by the launcher.

```powershell
$id = 'phase2-verify-xxxxxxxx'
$s = Get-Content -Raw ".artifacts/member2/state/$id.json" | ConvertFrom-Json
$s | Select-Object operation_id,pid,revision,status,stage,exit_code
$s.stages | ConvertTo-Json -Depth 8
Get-Content -LiteralPath $s.stdout -Tail 25 -Wait
Get-Content -LiteralPath $s.stderr -Tail 40
```

Use Ctrl+C to exit the log viewer. If you want to stop the specific worker, match the process start time against `started_at` before terminating its process tree. Compose services continue running. Completed stages and their original artifact paths are carried forward on resume. Use a fresh Images run if a code or dependency change invalidated the built images and scans.

```powershell
$p = Get-Process -Id $s.pid -ErrorAction SilentlyContinue
if ($s.status -in 'RUNNING','QUEUED' -and $p -and
    [Math]::Abs(($p.StartTime.ToUniversalTime() - ([DateTimeOffset]::Parse($s.started_at)).UtcDateTime).TotalSeconds) -lt 5) {
    taskkill /PID $s.pid /T /F
}
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase2.ps1 -Resume $id
```

The verification operation saves JUnit XML, readiness, snapshot metadata, synthetic run output and SSE event sequences, history, telemetry and replay artifacts. Gateway tests simulate the orchestrator over HTTP with real PostgreSQL and Redis. Replay fixtures exercise failure behavior with recorded outputs. The Compose probes exercise real services and local inference. The live Discover run returned zero proposals. The three live Validate runs abstained, so the live comparison had no numeric dimensions and the live challenge kept the original version. See the [handover](IMPLEMENTATION_HANDOVER.md) for verified outcomes and the [screenshot checklist](../screenshots/checklist.md) for the later browser session.

For the targeted scoring follow-up, use `phase2-live-b0d0b85e` as `$id`. The state identifies the original response reproduction, orchestrator-only rebuild/restart, live runs and acceptance stage. Read `original-score-probe.json` and `acceptance.json` under `$s.smoke`. A successful stage can mean that a response was captured. The final acceptance JSON identifies whether six scores, a supported proposal, a populated comparison, a challenge advance and a retrieval cache hit were actually observed. On resume, a recorded run ID is reused. Start a new grounded case only when the evidence or configuration justifies it.

## Publication after authorization

1. **Gateway and persistence** — Gateway, shared SQL migrations and database code, workflow request metadata, dependency groups and lockfile, and gateway persistence, ownership and cache tests.
2. **AgenticOps** — Trace collection, redaction, replay, drift, dashboard and CLI, the orchestrator's replay/trace instrumentation, and AgenticOps fixtures.
3. **Integration, CI and documentation** — Remaining orchestrator run-ID and retrieval cache wiring, KB revision endpoint, UI challenge timeout, Compose and environment wiring, CI, verification runners and documentation.

Open one PR from `feat/member2-gateway-agentops-24i-3014` targeting `dev` using the existing Git identity. Include the local fixture and live outcomes in the PR and ask Hamza to review the internal contracts and the unverified demo cases. The local evidence, credential file and editable DOCX stay outside Git.
