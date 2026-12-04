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

For verified Kubernetes captures, open a separate PowerShell tab and run `kubectl --kubeconfig .artifacts/member2/state/kind-vett.kubeconfig -n idea-validator port-forward svc/agentops 8013:8000`. Use an actual trace `$runId` from a completed workflow. Use the same URLs for Compose once Phase 2 exposes a local access path.

| Filename | Open and capture | Caption | Report |
| --- | --- | --- | --- |
| `trace.png` | Open `http://127.0.0.1:8013/runs/<run-id>/trace`. Show run ID, agents, latency and spend. | A workflow trace records agent calls, timing and cost. | §6 |
| `dashboard.png` | Open `http://127.0.0.1:8013/dashboard` after completed runs. Show cost, latency, caches, fallbacks and approvals. | The AgenticOps dashboard summarizes verified run telemetry. | §6 |
| `replay.png` | Run `Invoke-RestMethod -Method Post "http://127.0.0.1:8013/replay/$runId" \| ConvertTo-Json -Depth 12` and show outcome and replayed steps. | AgenticOps replays a completed run from recorded outputs. | §6 |
| `drift.png` | Open `http://127.0.0.1:8013/drift` after the baseline and comparison data are present. Show periods, coverage and differences. | The drift report compares source freshness, coverage and verdict distributions. | §6 |

## Kubernetes and Jenkins

In a dedicated evidence terminal, set `$env:KUBECONFIG = (Resolve-Path '.artifacts/member2/state/kind-vett.kubeconfig').Path`. Capture the isolated bad rollout before invoking undo. Replace the Jenkins job name and build number with the actual verification run.

| Filename | Open and capture | Caption | Report |
| --- | --- | --- | --- |
| `jenkins-pass.png` | Open `http://127.0.0.1:8081/job/<job>/<build>/` for the successful build. Show the commit and all stages. | Jenkins built, pushed, deployed and smoke-tested the selected revision. | §7 |
| `jenkins-fail.png` | Open `http://127.0.0.1:8081/job/<job>/<build>/console` for the deliberately failing isolated build. Show the failure and halted promotion. | The isolated Jenkins failure stopped promotion. | §7 |
| `pods.png` | Run `kubectl get pods -n idea-validator -o wide` after deployment. Show all seven services and both stores ready. | The application services and data stores are running and ready. | §7 |
| `resources.png` | Run `kubectl top pods -n idea-validator --containers` under the documented load with metrics available. Show CPU and memory measurements. | Kubernetes reports measured container CPU and memory under test load. | §7 |
| `hpa.png` | Run `kubectl get hpa -n idea-validator -o wide` during the verified load exercise. Show gateway targets, current utilization and replicas. | The gateway autoscaler reports live utilization and replica counts. | §7 |
| `rollout.png` | After deploying a new verified SHA, run `kubectl rollout status deploy/gateway-data -n idea-validator` and `kubectl rollout history deploy/gateway-data -n idea-validator`. Show the new revision and successful status. | The gateway deployment successfully rolls to the new revision. | §7 |
| `rollback.png` | After documenting the failed image rollout, run `kubectl rollout undo deploy/gateway-data -n idea-validator` and `kubectl rollout status deploy/gateway-data -n idea-validator`. Show the failure, undo and recovery. | Kubernetes rolls back the bad gateway image and restores readiness. | §7 |
| `network-policy.png` | After Calico policies are applied, run the same command against `deploy/agents-orch` and `deploy/scouts-tools`. Example for the first deployment is `kubectl exec -n idea-validator deploy/agents-orch -- python -c "import urllib.request; print(urllib.request.urlopen('https://example.com',timeout=5).status)"`. Show the blocked call and the successful scouts call. | Calico blocks external egress from the orchestrator and allows the designated scouts service. | §7 |
| `eval-job.png` | Run `kubectl get jobs -n idea-validator` and `kubectl logs job/evaluation -n idea-validator` once the Job succeeds. Show the evaluation results. | The Kubernetes Job runs the project evaluation against the recorded criteria. | §7 |
| `cronjob.png` | Run `kubectl get cronjobs,jobs -n idea-validator` after ingestion and freshness jobs finish. Show the parent schedules and completed executions. | Kubernetes executes the scheduled ingestion and freshness jobs. | §7 |
