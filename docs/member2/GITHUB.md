# GitHub review and evidence

GitHub reports both `main` and `dev` as protected. Use focused feature branches and PRs against `dev`. Link the issue for each task and request review from the other student. Use the four required gates `lint-and-type`, `unit-and-gate-tests`, `docker-build-and-scan` and `k8s-manifest-validate`. Hosted runs also show the CI scope check and seven individual image build and scan jobs. The retrieval gate uses the 1,774-card snapshot with Recall@5 1.000 and MRR@5 0.950 as the hosted baseline. [Screenshot captions](../screenshots/checklist.md)

## Recorded reviews and Actions runs

| Evidence | Verified result |
| --- | --- |
| [Implementation PRs #1](https://github.com/m-hamza-atif/Vett/pull/1), [#2](https://github.com/m-hamza-atif/Vett/pull/2), [#3](https://github.com/m-hamza-atif/Vett/pull/3) and [#6](https://github.com/m-hamza-atif/Vett/pull/6) | Huzaima authored them, Hamza approved them, and they merged into `dev`. |
| [PR #8](https://github.com/m-hamza-atif/Vett/pull/8) | Huzaima approved Hamza's PR. The captured merge reports 12 passing checks. |
| [PR #13 Actions run](https://github.com/m-hamza-atif/Vett/actions/runs/47584588136) | Successful hosted checks for the corrective release. |
| [PR #3 Actions run](https://github.com/m-hamza-atif/Vett/actions/runs/47391444428) | Historical Phase 3 failure in `lint-and-type`. The other jobs shown in the capture passed. |
| [PR #14](https://github.com/m-hamza-atif/Vett/pull/14) | Hamza's two controlled What-if UI images passed 12 hosted checks, were approved by Huzaima and merged into `dev` at `26997ebd3b05c085dc099484c0c7ced1fbd1ffdd`. |

## Intentional merge conflict

Huzaima completed [PR #15](https://github.com/m-hamza-atif/Vett/pull/15) and captured GitHub showing the unresolved conflict and then reporting no conflicts with the base.

| Item | Verified value |
| --- | --- |
| Head | `demo/conflict-feature-24i-3014-20261206-152042` |
| Base | `demo/conflict-base-24i-3014-20261206-152042` |
| Conflicting file | `docs/merge-conflict-demo.txt` |
| Base edit | Deployment review: platform verification required. |
| Head edit | Deployment review: integration verification required. |
| Resolution | Deployment review: platform and integration verification required. |
| Resolution commit | [`080b3582de16779dc94afc6a67fd921a94afd26e`](https://github.com/m-hamza-atif/Vett/commit/080b3582de16779dc94afc6a67fd921a94afd26e) |
| Final status | Merged into the demo base on December 6, 2026, at [`78c876afc896c386c22f86898ca1e246284cf535`](https://github.com/m-hamza-atif/Vett/commit/78c876afc896c386c22f86898ca1e246284cf535). |

The demonstration file is absent from both `main` and `dev`. Preserve the demo branches and evidence. [Before resolution](../screenshots/merge-conflict.png) ? [After resolution](../screenshots/merge-conflict-resolved.png)

## Task issue audit

Guide ?4.2 requires one issue per task linked to its PR. PR descriptions reference #4 ? #5, #7 ? #8, #10 ? #11 and #12 ? #13. GitHub showed issue #4 closed and issues #7, #10 and #12 open. The latter three PRs merged into `dev` while `main` was the default branch. No task issue association was found for PRs #1, #2, #3, #6, #9, #14 or the isolated exercise PR #15. These are gaps in the recorded workflow. [Issues](https://github.com/m-hamza-atif/Vett/issues?q=is%3Aissue) ? [Pull requests](https://github.com/m-hamza-atif/Vett/pulls?q=is%3Apr)
