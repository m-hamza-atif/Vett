# Phase 3 Kubernetes and Jenkins runbook

Jenkins `vett-delivery` build #6 succeeded at published application revision `822a3a67b27707a853ca4aa0e2be479385d29596`. Seven image digests matched, nine workloads were Ready, five PVCs were Bound, and authenticated ingress, SSE, persistence and Calico passed. Historical `vett-rehearsal` build #3 recorded the deliberately failed image exercise. See the [final handover](IMPLEMENTATION_HANDOVER.md) and [saved screenshot captions](../screenshots/checklist.md).

## Starting Vett

Start Docker Desktop in Linux-container mode and the existing Ollama runtime. For the Vett cluster, use the private kubeconfig at `.artifacts/member2/state/kind-vett.kubeconfig`. The [platform runbook](PLATFORM.md) covers recovering Kind and Calico if they have stopped. The Compose stack and its volumes are separate and can remain available during Kubernetes verification.

```powershell
Set-Location -LiteralPath 'E:\SCD Project\Vett'
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase3.ps1 -Mode Platform
# Once the platform operation completes
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase3.ps1 -Mode Deploy
# Queue Jenkins behind the deployment and acceptance operation
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\member2\Start-Phase3.ps1 -Mode Jenkins
```

`Platform` checks Calico, restores or reuses the local registry and Ollama configuration, provisions Secrets and installs the versioned Traefik controller and Metrics Server. `Deploy` freezes the current worktree, validates manifests against the cluster, builds and pushes seven images, applies the release, seeds or checks the KB, then runs acceptance and the evaluation Job. `Jenkins` uses the same frozen snapshot as the deployed local rehearsal and runs the normal delivery followed by a deliberately failed delivery. It waits in the detached worker for the deployment to finish using the shared runtime.

Kustomize hashes the runtime and verdict ConfigMaps. It reads the canonical `config/verdict_rules.yaml` outside `k8s/`. To render, use `kubectl kustomize k8s --load-restrictor LoadRestrictionsNone`. The render has placeholder image tags. Use the delivery runner to substitute the actual revision and apply it.

On this Docker Desktop installation, Kind reaches Windows Ollama at `192.168.65.254:11434`. The platform runner verifies this IP against `getent ahostsv4 host.docker.internal` in the node. If the address changes, update both `k8s/runtime.env` and the exact `ollama-local` policy CIDR and revalidate. Debate uses `llama3.2:3b`. The scorer uses `llama-vett:3b`, which must be imported before deployment. The retrieval check verifies Ollama 0.32.4 and the `nomic-embed-text` digest. [Trained scorer setup](FINE_TUNED_SCORER.md)

The Secrets bootstrap reads the existing ignored `.env` or generates missing local credentials. It passes data to Kubernetes on stdin and preserves existing Secrets across retries. Set optional `GROQ_API_KEY` and `GITHUB_TOKEN` before provisioning; only scouts can read them. If they are added later, recreate just `vett-hosted` through the local bootstrap and roll scouts. PostgreSQL and Redis run as their image users with authenticated probes and dedicated PVCs. Preserve the matching database credentials for initialized volumes.

## Access and policy

- Open [Vett UI](http://127.0.0.1:8080/) and [gateway readiness](http://127.0.0.1:8080/api/ready). The Kind port mapping binds to loopback. Traefik strips `/api` and supports SSE and Streamlit WebSocket upgrade without a buffering middleware.
- To view AgenticOps, set the private kubeconfig and run `kubectl -n idea-validator port-forward svc/agentops 8014:8000`. Use the `AGENTOPS_OPERATOR_TOKEN` from your ignored local settings in the Authorization header. The service is absent from the Ingress. The backfill procedure uses `kubectl -n idea-validator exec deploy/agentops -- python -m services.agentops.src.cli backfill /app/fallback/traces/fallback.jsonl`.
- Calico denies ingress and egress by default inside `idea-validator`. DNS goes to CoreDNS on TCP or UDP 53. The policy allows labelled peers on the precise service ports. Direct public HTTP(S) is confined to scouts. The public IPv4 rule excludes private, local, and reserved ranges. The deployment targets the existing IPv4-only Kind pod network. CoreDNS resolves DNS on behalf of workloads, including external names. The application policy controls direct connections.
- The runner resolves one public IPv4 for `example.com` from scouts, tests authenticated TLS to that same address in both pods, and checks that agents-orch fails at the TCP connection stage. It also tests internal DNS, the gateway and KB paths, authorised Ollama paths, and denied UI-to-PostgreSQL and scouts-to-Ollama paths. See original commands and exit codes under the `network-policy` stage's result directory.
- Embedded Chroma, AgenticOps trace projections and the orchestrator's process-local run state each use a single writer. Those three deployments use Recreate to avoid concurrent writers and overlapping orchestrator processes on one volume. Replacing the orchestrator interrupts active workflows and loses in-memory challenge context. PostgreSQL keeps completed verdicts and recorded events.
- Gateway replicas share PostgreSQL ownership and Redis. The HPA targets 65% of requested CPU with one to three replicas. The bounded concurrent `GET /health` exercise from the UI pod scaled from one to three and reached an observed HPA average of 750m. The CPU limit became visible in the observed peak. Ollama and its models are outside the pod resource totals.

Four complete `kubectl top pods --containers` samples cover the live workflow window and 22:23:38–22:24:10 PKT during the end of the health-load exercise and cooldown. The table reports the combined observed ranges, including UI load-generator CPU. Requests leave room for the observed steady use. Limits leave room for migrations, SSE bursts and KB embedding or ingestion. PostgreSQL had the highest CPU in the live workflow sample and the KB had the highest steady memory. The gateway's health-load exercise separately reached its 750m CPU limit in HPA observations. The windows are short and Ollama GPU and host memory sit outside these measurements.

| Workload | CPU / memory observed | CPU request / limit | Memory request / limit |
| --- | --- | --- | --- |
| UI | 3–500m / 54–81Mi | 50m / 500m | 128Mi / 512Mi |
| Gateway | 5–244m / 62–67Mi | 100m / 750m | 96Mi / 384Mi |
| Scouts | 3–30m / 71–74Mi | 60m / 750m | 96Mi / 512Mi |
| KB | 2–14m / 113–125Mi | 150m / 1500m | 256Mi / 1024Mi |
| Orchestrator | 5–36m / 71–83Mi | 100m / 750m | 128Mi / 512Mi |
| Scorer | 3–7m / 62–64Mi | 60m / 500m | 96Mi / 384Mi |
| AgenticOps | 3–20m / 64–69Mi | 80m / 750m | 128Mi / 512Mi |
| PostgreSQL | 22–76m / 33–38Mi | 100m / 750m | 128Mi / 512Mi |
| Redis | 7–9m / 6–12Mi | 50m / 400m | 64Mi / 256Mi |

## Jenkins delivery

Open [the loopback Jenkins rehearsal job](http://127.0.0.1:8085/job/vett-rehearsal/). The user is `vett-local`. Retrieve its password privately from `.artifacts/member2/state/jenkins-local/admin-password`. Jenkins home is a named Docker volume. Jenkins uses a dedicated namespace Role and a TLS-verified kubeconfig stored as a Jenkins file credential. The service account token has a requested lifetime of seven days. To renew it, rerun controller setup during a quiet period. Docker socket access gives Jenkins host Docker control. Limit access to the local account and run only trusted Vett pipelines.

The rehearsal records a `dev-<fingerprint>` tag and the base Git SHA. It never creates a local Git commit. For later delivery after publication is authorized, set `VETT_SCM_BRANCH` to the published feature branch for verification and `dev` after merge. Restart controller setup with that environment variable to provision `vett-delivery`. Vett is public, so its HTTPS checkout needs no GitHub credential. The SCM job tags images from the first seven characters of its actual checked-out commit. Jenkins polls every two minutes and runs full evaluation nightly during the 03:00 hour in Asia/Karachi. `RUN_EVALUATION` adds the same gate to a manual build.

The pipeline records the promoted manifest only after successful rollout, ingestion, ingress smoke and, when requested, nightly evaluation. The local smoke verifies UI and API health and readiness, WebSocket upgrade, registration, login, a stored profile and authenticated Validate clarification through SSE. SCM delivery additionally runs Validate through completion and checks persisted history. The controlled failure parameter is restricted to the local rehearsal. It selects a deliberately missing gateway image while an available gateway replica serves traffic, then reapplies the last promoted manifest. Build stage results, console output and job URLs go to the Jenkins operation results.

Evaluation Job `phase3-verification-a06188ee-evaluation` completed with Recall@5 1.000, MRR@5 0.950, and all 21 tests passing. The earlier outer worker exit 1 came from an incomplete metrics sample. The postcheck replaced that sample and the evidence reconciliation retains both original statuses. The ingestion Job `phase3-deploy-434002bf-ingestion` completed from the active `scouts-ingestion` CronJob template and seeded all 1,774 cards.

## Monitoring and recovery

Commands below use the deployment operation ID. Other checkpoints are `phase3-jenkins-041c9e65` for the successful delivery and the first failing attempt, `phase3-jenkins-31626e5e` for the corrected failure rehearsal, `phase3-verification-a06188ee` for the completed network and evaluation evidence, and `phase3-postchecks-f9632099` for recovered ingress and the replacement metrics series.

```powershell
$s = Get-Content -Raw -LiteralPath 'E:\SCD Project\Vett\.artifacts\member2\state\phase3-deploy-b73834fc.json' | ConvertFrom-Json
$s | Select-Object operation_id,status,stage,exit_code,pid,worker_pid,started_at,completed_at,external_job_ids
$s.stages.PSObject.Properties | ForEach-Object { [pscustomobject]@{Stage=$_.Name; Status=$_.Value.status; Exit=$_.Value.exit_code; Results=$_.Value.results} }
Get-Content -LiteralPath $s.stdout -Tail 30
Get-Content -LiteralPath $s.stderr -Tail 30
Get-Process -Id $s.pid,$s.worker_pid -ErrorAction SilentlyContinue
```

```powershell
Get-Content -LiteralPath 'E:\SCD Project\Vett\.artifacts\member2\logs\phase3-deploy-b73834fc.stdout.log' -Tail 25 -Wait
Get-Content -Raw -LiteralPath 'E:\SCD Project\Vett\.artifacts\member2\state\phase3-jenkins-31626e5e.json' | ConvertFrom-Json | Select-Object status,stage,exit_code,external_job_ids
```

Stopping the shell alone leaves its worker and child commands active. To stop this operation, first check that its recorded process still belongs to the same start time. Terminate the process tree only for that operation. Kubernetes Jobs or Jenkins builds already submitted are separate processes. Use their recorded names or URLs to stop the particular Job or build if needed. Avoid interruption during the bad-image rehearsal, or restore the recorded previous manifest with `python -m scripts.kubernetes.release rollback --evidence <release-directory>` before resuming.

```powershell
$s = Get-Content -Raw -LiteralPath 'E:\SCD Project\Vett\.artifacts\member2\state\phase3-deploy-b73834fc.json' | ConvertFrom-Json
$process = Get-Process -Id $s.pid -ErrorAction SilentlyContinue
if ($s.status -eq 'RUNNING' -and $process -and [Math]::Abs(($process.StartTime.ToUniversalTime() - ([DateTimeOffset]::Parse($s.started_at)).UtcDateTime).TotalSeconds) -lt 120) { taskkill.exe /PID $s.pid /T }
powershell -NoProfile -ExecutionPolicy Bypass -File 'E:\SCD Project\Vett\scripts\member2\Start-Phase3.ps1' -Resume phase3-deploy-b73834fc
```

Resume inherits successful stage outputs and the original image snapshot. Start a new operation when changed image inputs need a new source fingerprint. To pause just the Vett Compose application stack, run `docker compose --profile integration stop` from the repository and restart with `docker compose --profile integration up -d`. Both preserve the Compose volumes. To inspect Kubernetes at any point, use `kubectl --kubeconfig .artifacts/member2/state/kind-vett.kubeconfig -n idea-validator get pods,pvc,ingress,hpa,cronjob,job`.

## Team acceptance

The live Kubernetes scorer returned HTTP 200 and identified `llama-vett:3b` in the response body and header. AgenticOps replay and persistence passed. The live positive Challenge passed, and isolated live marketing-citation relevance remains inconclusive. The team agreed on the existing implementation for submission. The before/after calibration matrices are available in Hamza's updated report. Report the historical Phase 2 and Phase 3 observations at their original revisions. [Final acceptance and contribution handover](IMPLEMENTATION_HANDOVER.md)
