# Submission screenshots

Screenshots of end-to-end behavior should come from a verified run. Capture the relevant output and keep secret values outside the frame.

| File | How to capture it |
| --- | --- |
| `finetune-training.png` | Open the completed Colab training cell. Show the GPU, row count, runtime and loss. |
| `finetune-comparison.png` | Preview `eval/scorer/comparison.md`. Capture the entire comparison table and its notes. |
| `retrieval.png` | From the repo root run `uv run --locked pytest -q -s eval/retrieval` with Ollama configured. Capture query ranks, Recall@5 and MRR@5. |
| `profile.png` | In the running UI sign in, open Profile, and save filled-in skills, time, compute and goals. Capture the saved profile. |
| `discover.png` | Open Discover, submit a niche and approve the budget when prompted. Show the completed proposals with their supporting evidence. |
| `verdict.png` | Open Validate, submit a detailed idea and wait for the verdict. Expand the gates and at least one dimension so the citation is visible. |
| `challenge.png` | Expand Challenge a claim on a completed verdict. Submit a specific claim and capture the returned review and any recomputed score. |
| `what-if.png` | Expand What would make this GO on a result with a suggestion. Apply a change and open the updated version in Idea history. Capture the new version. |
| `insufficient-evidence.png` | Validate an idea with scarce evidence and capture the abstention and evidence gate details. |
| `trace.png` | Open the AgentOps trace for a successful run and show the run ID, tool or model steps, elapsed times and spend. |
| `dashboard.png` | Open the AgentOps dashboard and show its current metrics and run or replay summary. |
| `drift.png` | Run the ingestion drift comparison and capture its baseline, current snapshot and reported changes. |
| `protected-main.png` | In GitHub show the `main` branch rule and a PR with required checks and review. |
| `merge-conflict.png` | Capture the intentional merge conflict and its resolution PR history. |
| `actions-pass.png`, `actions-fail.png` | Capture a successful GitHub Actions check and a deliberately failing check with the failing job visible. |
| `jenkins-pass.png`, `jenkins-fail.png` | Capture a successful Jenkins deployment and a deliberately failing pipeline with the stage visible. |
| `pods.png` | Run `kubectl get pods -n idea-validator`. Show all deployments and data-store pods ready. |
| `rollout.png`, `rollback.png` | Show the rollout status, the failed revision and the recovery with `kubectl rollout undo`. |
| `network-policy.png` | Execute the authorized egress check from a non-scout pod and scouts pod. Capture the blocked and allowed results. |

Use the screenshot filename as its reference when inserting a one-line caption in the report or screenshot appendix.
