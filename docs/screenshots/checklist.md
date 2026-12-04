# Submission screenshots

Capture genuine results manually. Save each image as `docs/screenshots/<filename>` and use its one-line caption in the matching report section. Preserve the existing fine-tuning and retrieval images. Keep credentials and personal data out of the frame.

## Git and GitHub Actions

Use the feature PR number and the actual Actions run IDs in the URLs below. Capture the conflict before resolving it and the isolated failure before closing that PR. Follow the [GitHub evidence steps](../member2/GITHUB.md).

| Filename | Open and capture | Caption | Report |
| --- | --- | --- | --- |
| `protected-main.png` | Open `https://github.com/m-hamza-atif/Vett/settings/branches` after saving. Show the `main` rule, required review, and four checks. | The main branch requires peer approval and four passing checks. | §7 |
| `peer-reviewed-pr.png` | Open `https://github.com/m-hamza-atif/Vett/pull/<PR>` after the peer approval and successful checks. Show base `dev`, the approval and the merge status. | The Phase 1 pull request passed required checks and peer review. | §7, §9 |
| `merge-conflict.png` | Open the demo PR at `https://github.com/m-hamza-atif/Vett/pull/<demo-PR>` before merging the demo base into the topic. Show the two branches and conflict banner. | The demonstration pull request reports a conflict on the same documentation line. | §7 |
| `merge-conflict-resolved.png` | Reopen the same demo PR after pushing the resolution. Show the resolution commit and that GitHub reports no conflict. | The topic branch resolves the demonstration conflict. | §7 |
| `actions-pass.png` | Open `https://github.com/m-hamza-atif/Vett/actions/runs/<green-ID>` after all four required jobs succeed. Include the run ID and commit. | GitHub Actions passed tests, retrieval, image scanning and manifest validation. | §7 |
| `actions-fail.png` | Open `https://github.com/m-hamza-atif/Vett/actions/runs/<failed-ID>` for the isolated demo and expand the manifest job. Show the validation error. | Manifest validation rejects the invalid Namespace field on an isolated branch. | §7 |

## Retrieval, training and application

For Compose the UI is `http://127.0.0.1:8501` once the integration profile is healthy and the snapshot is seeded. Use test accounts and test ideas for screenshots. Capture a Kubernetes run through the ingress at `http://127.0.0.1:8080` after Phase 3 deployment.

| Filename | Open and capture | Caption | Report |
| --- | --- | --- | --- |
| `retrieval.png` | Run the [retrieval check](../member2/PLATFORM.md) and view its stdout after PASS. Show all query ranks, Recall@5 and MRR@5. A verified image already exists. | The retrieval benchmark reports known-item Recall@5 and MRR@5 on 20 queries. | §4 |
| `finetune-training.png` | Open the completed Colab training cell linked from the team training notebook. Show GPU, training row count, runtime, and loss. The existing image already captures this result. | The Colab run records the QLoRA training hardware, duration and loss. | §5 |
| `finetune-comparison.png` | Preview [scorer comparison](../../eval/scorer/comparison.md). Show the full comparison table and notes. An existing image already captures this result. | The held-out scorer benchmark compares base, fine-tuned and hosted models. | §5 |
| `profile.png` | At the UI URL, sign in and save Profile. Show saved skills, time, compute and goals. | The authenticated student profile persists and remains editable. | §2 |
| `discover.png` | At the UI URL, open Discover, submit a niche, respond if prompted and wait for completion. Show proposals with supporting evidence. | Discover ranks niche ideas and displays their supporting evidence. | §6 |
| `verdict.png` | At the UI URL, run Validate with a detailed idea. Show the verdict, expanded gates, and a dimension with a citation. | Validate shows the deterministic verdict, gates and evidence-backed scores. | §3 |
| `challenge.png` | At the UI URL, expand Challenge a claim on a completed verdict. Submit a specific claim and show the review. | The Critic reviews a claim against the cited evidence. | §6 |
| `what-if.png` | At the UI URL, apply a suggested change on a verdict with a what-if option, then open Idea history. Show the resulting version 2. | A what-if change produces a second idea version. | §3 |
| `insufficient-evidence.png` | At the UI URL, validate a test idea with scarce evidence. Show the abstention and evidence gate detail. | The verdict abstains when evidence fails the coverage gate. | §3 |
| `full-stack.png` | At the UI URL, show a completed run with history or the comparison view after running both Discover and Validate. | The UI uses authenticated workflows and displays stored results. | §7 |

## AgenticOps

For Compose, use the local AgenticOps port 8013 and the operator credential. For future Kubernetes captures, run `kubectl --kubeconfig .artifacts/member2/state/kind-vett.kubeconfig -n idea-validator port-forward svc/agentops 8013:8000`. Set `$runId` to a real completed run from the verification JSON or browser session. In a terminal with the local operator token loaded, set `$ops = @{ Authorization = "Bearer $env:AGENTOPS_OPERATOR_TOKEN" }` without showing the token in screenshots. Sign in as `ops` when the browser prompts for dashboard credentials.

| Filename | Open and capture | Caption | Report |
| --- | --- | --- | --- |
| `trace.png` | Run `Invoke-RestMethod -Headers $ops "http://127.0.0.1:8013/runs/$runId/trace"` using a completed live run. Show run ID, agents, latency and spend. | A workflow trace records agent calls, timing and cost. | §6 |
| `dashboard.png` | Open `http://127.0.0.1:8013/dashboard` after completed runs. Show cost, latency, caches, fallbacks and approvals. | The AgenticOps dashboard summarizes verified run telemetry. | §6 |
| `replay.png` | Run `Invoke-RestMethod -Method Post -Headers $ops "http://127.0.0.1:8013/replay/$runId" \| ConvertTo-Json -Depth 12` and show outcome and replayed steps from a complete recording. | AgenticOps replays a completed run from recorded outputs. | §6 |
| `drift.png` | Open `http://127.0.0.1:8013/drift` after the baseline and comparison data are present. Show periods, coverage and differences. | The drift report compares source freshness, coverage and verdict distributions. | §6 |

## Phase 2 Compose verification

Use the [Phase 2 runbook](../member2/PHASE2.md) to reopen the same Compose project. Use synthetic demo inputs. The UI captures above still apply to Phase 2, including `profile.png`, `discover.png`, `verdict.png`, `challenge.png`, `what-if.png` and `full-stack.png`.

The completed worker is `phase2-verify-4a420599`. Run `$s = Get-Content -Raw '.artifacts/member2/state/phase2-verify-4a420599.json' | ConvertFrom-Json` to find the saved `smoke` folder and the original stage artifacts. The recorded Discover had zero proposals; its result cannot illustrate a supported proposal. The three Validate runs support an abstention capture. They produced no numeric dimension scores for `verdict-compare.png`, and the live challenge retained version 1. Capture an advancing challenge or a populated comparison only after a genuine run produces it. The drift capture can show actual KB freshness and the explicit insufficient-data result for verdict drift.

| Evidence ID and filename in `docs/screenshots/` | State, command or URL and what must be visible | Caption | Report |
| --- | --- | --- | --- |
| P2-01 `compose-services.png` | With the integration profile running, run `docker compose --profile integration ps`. Show all seven application services plus PostgreSQL and Redis. | The integration profile runs all seven services and both data stores. | §7 |
| P2-02 `compose-ready.png` | Run `8501,8012,8013 \| ForEach-Object { "Port $_"; Invoke-RestMethod "http://127.0.0.1:$_/health"; Invoke-RestMethod "http://127.0.0.1:$_/ready" }` after startup. | Streamlit, gateway and AgenticOps return successful health and readiness responses. | §7 |
| P2-03 `auth-profile.png` | Open `http://127.0.0.1:8501`, sign in with the demo account, update Profile, sign out and sign in again. Show the persisted profile after re-entry. | The authenticated student's profile is persisted across sessions. | §2 |
| P2-04 `live-agent-events.png` | Start a fresh Validate from `http://127.0.0.1:8501`. While it runs, expand Agent activity and show stages and tool names. A saved worker event sequence is available for reopening via `$s.smoke`. | The gateway streams agent steps and usage during a live workflow. | §6 |
| P2-05 `verdict-compare.png` | From `http://127.0.0.1:8501`, open Idea history after two ideas finish. Select both ideas and show six-dimension comparison. | Comparison reads both authorized verdicts from stored history. | §3 |
| P2-06 `postgres-history.png` | Run `docker compose --profile integration exec -T postgres psql -U vett -d vett -c 'SELECT status,count(*) FROM runs GROUP BY status; SELECT count(*) FROM verdicts; SELECT count(*) FROM dimension_scores;'` after the demo. | PostgreSQL stores completed runs, verdicts and dimension scores. | §7 |
| P2-07 `redis-verdict-cache.png` | Run `docker compose --profile integration exec -T redis redis-cli --scan --pattern 'vett:verdict:*'` after opening the same stored version twice. Use the saved `history.json` to show the repeat response's `cache_hit` field. | The repeated history lookup uses Redis for the stored verdict. | §7 |
| P2-08 `phase2-regression.png` | Use the completed worker's state. Run `$s.stages.regression` and `Get-Content (Join-Path $s.stages.regression.results 'pytest.xml') -TotalCount 1` or open the original worker stdout and find `44 passed in 14.25s`. Show the test count and exit code. | All 44 regression tests passed, including real PostgreSQL and Redis integration. | §7 |

## Kubernetes and Jenkins

In a dedicated evidence terminal, set `$env:KUBECONFIG = (Resolve-Path 'E:\SCD Project\Vett\.artifacts\member2\state\kind-vett.kubeconfig').Path`. Save the manual captures in `docs/screenshots/`. Use the stage results paths in the [Phase 3 runbook](../member2/PHASE3.md) to reopen original outputs for transient states. Jenkins build numbers come from the operation's `external_job_ids`.

| Evidence ID and filename | Open and capture | Caption | Report |
| --- | --- | --- | --- |
| P3-01 `pods.png` | Run `kubectl -n idea-validator get pods -o wide` after rollout. Show seven application and two data pods ready. | The application services and data stores are ready in Kind. | §7 |
| P3-02 `storage-ingress.png` | Run `kubectl -n idea-validator get pvc,svc,ingress` with all PVCs Bound. Include `http://127.0.0.1:8080/api/ready` in a separate pane. | Five bound claims back the application and data stores, with routing through the loopback ingress. | §7 |
| P3-03 `resources.png` | Run `kubectl -n idea-validator top pods --containers`. Reopen `resources-sample-1.json` through `resources-sample-3.json` for the report's measured window. | Metrics Server reports observed pod CPU and memory. | §7 |
| P3-04 `hpa.png` | Run `kubectl -n idea-validator get hpa gateway-data -o wide`. Reopen `hpa-load-samples.json` from a completed load exercise to show replica changes if observed. | The gateway HPA reads live CPU utilization at its configured target. | §7 |
| P3-05 `cronjob.png` | Run `kubectl -n idea-validator get cronjob scouts-ingestion`, `kubectl -n idea-validator get job phase3-deploy-434002bf-ingestion`, and `kubectl -n idea-validator logs job/phase3-deploy-434002bf-ingestion`. Show the schedule, completion and three-source KB counts. | A manually instantiated Job from the active CronJob seeded 1,774 cards across three sources. | §7 |
| P3-06 `eval-job.png` | Run `kubectl -n idea-validator get job phase3-verification-a06188ee-evaluation` and `kubectl -n idea-validator logs job/phase3-verification-a06188ee-evaluation`. Show completion, both retrieval metrics, and 21 passed tests. After the Job expires, reopen the original `phase3-verification-a06188ee-evaluation-job.json` and `phase3-verification-a06188ee-evaluation-logs.json` under that operation's `jobs/` directory. | The completed evaluation Job recorded Recall@5 1.000, MRR@5 0.950 and 21 passing tests. | §7 |
| P3-07 `rollout.png` | Run `kubectl -n idea-validator rollout history deployment/gateway-data`. Reopen `rollout-initial.json`, `rollout-valid.json` and `rollout-updated.json` from the original demonstration. Show the update command, ready rollout and old/new image references. | A valid gateway image rolled out with a new Deployment revision. | §7 |
| P3-08 `rollback.png` | Reopen `rollout-bad-pods.json`, `rollout-undo.json`, and `rollout-after-undo.json` after the demonstration. Show the image pull error and ready previous image. The Jenkins failure is also reopenable by build URL. | Kubernetes detected a missing image and restored the ready gateway with rollout undo. | §7 |
| P3-09 `network-policy-blocked.png` | Reopen `non-m5-external-blocked.json` from the successful policy check. Show the orchestrator command, pinned IP and TCP timeout. | Calico blocks the orchestrator's public TCP connection. | §7 |
| P3-10 `network-policy-allowed.png` | Reopen `m5-external-allowed.json` from the same check. Show scouts, the same IP, TLS verification and the HTTP status. | Scouts reaches the same public destination over verified HTTPS. | §7 |
| P3-11 `jenkins-pass.png` | Open `http://127.0.0.1:8085/job/vett-rehearsal/1/`. Show the checked source, stage outcomes, and build result. | Jenkins build #1 delivered and smoke-tested the frozen local release. | §7 |
| P3-12 `jenkins-fail.png` | Open `http://127.0.0.1:8085/job/vett-rehearsal/3/console`. Show the build number, missing image failure, restored gateway and halted promotion. Reopen `jenkins-failed-pods.json` and `jenkins-restored-release.json` in `results/phase3-jenkins-31626e5e/` for the pod state and image. | Jenkins build #3 failed on the missing gateway image and restored the previous deployment. | §7 |
| P3-13 `k8s-agentops.png` | Run `kubectl -n idea-validator port-forward svc/agentops 8014:8000`. Open the authenticated `/dashboard` and `/drift` on port 8014 with the local operator header. Use the saved Kubernetes workflow traces and replay result for separate captures. | AgenticOps reports stored trace activity and drift from the Kubernetes deployment. | §6 |
