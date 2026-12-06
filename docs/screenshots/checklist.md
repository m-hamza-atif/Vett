# Submission screenshots

Each image has a one-line appendix caption. The deployment revision was `822a3a6`. PR #14 later added two controlled What-if UI images to `dev`. Both use fixed scores, a simulated gateway and the real verdict engine. [PR #14](https://github.com/m-hamza-atif/Vett/pull/14)

## Final Member 2 evidence

| Image | Caption | Report section |
| --- | --- | --- |
| [protected-dev.jpg](protected-dev.jpg) | The saved dev protection rule requires a PR, one approval, dismissal of stale approvals and passing checks. | ?7 |
| [peer-reviewed-pr.png](peer-reviewed-pr.png) | Huzaima approved PR #8, which passed 12 hosted checks and merged into dev. | ?7 |
| [actions-pass.png](actions-pass.png) | The hosted PR #13 run completed successfully, including tests, image scans and manifest validation. | ?7 |
| [actions-fail.png](actions-fail.png) | The historical Phase 3 PR #3 run failed the lint-and-type job. | ?7 |
| [merge-conflict.png](merge-conflict.png) | GitHub shows the unresolved conflict in the demo file on PR #15. | ?7 |
| [merge-conflict-resolved.png](merge-conflict-resolved.png) | GitHub reports no conflicts with the demo base after the PR #15 resolution commit. | ?7 |
| [jenkins-published.png](jenkins-published.png) | Published Jenkins vett-delivery build #6 succeeded at application revision 822a3a6. | ?7 |
| [jenkins-fail.png](jenkins-fail.png) | Historical Jenkins vett-rehearsal build #3 failed during the missing-image rollback exercise. | ?7 |
| [pods.png](pods.png) | The running Kind deployment shows all seven application pods and both data pods ready. | ?7 |
| [rollout.png](rollout.png) | Saved Phase 3 output shows the gateway rollout advancing from deployment revision 1 to 2. | ?7 |
| [rollback.png](rollback.png) | Saved Phase 3 output shows ImagePullBackOff for the missing gateway image and a successful rollback. | ?7 |
| [network-policy-blocked.png](network-policy-blocked.png) | Saved PR #8 release evidence shows Calico blocking the orchestrator while scouts reaches the same destination over verified HTTPS. | ?7 |
| [discover-history.png](discover-history.png) | Idea history reopens a persisted Discover proposal at version 3 with an INSUFFICIENT EVIDENCE verdict. | ?6 |
| [what-if-kubernetes-history.png](what-if-kubernetes-history.png) | Saved Kubernetes What-if results show a completed workflow and a persisted version 2 with INSUFFICIENT EVIDENCE. | ?3 |
| [trace.png](trace.png) | The saved PR #8 Discover trace lists AgenticOps steps with model and tool calls, tokens, cost and latency. | ?6 |
| [dashboard.png](dashboard.png) | The saved PR #8 AgenticOps dashboard shows historical run statuses, token usage, cache hits and latency. | ?6 |
| [drift.png](drift.png) | The saved drift report shows 1,774 cards on each side, zero source-distribution drift and insufficient verdict samples. | ?6 |

The original `discover.png` and `what-if.png` from Huzaima's report package use distinct repository filenames to preserve Hamza's published images. The rollout, rollback, policy, Kubernetes What-if, trace, dashboard and drift captures show saved historical results. See the [Git evidence](../member2/GITHUB.md) and [release handover](../member2/IMPLEMENTATION_HANDOVER.md).

## Previously published evidence

| Image | Caption | Report section |
| --- | --- | --- |
| [protected-main.png](protected-main.png) | The saved GitHub settings show main branch protection and its review and check settings. | ?7 |
| [profile.png](profile.png) | Profile shows the signed-in student's editable skills, constraints and goals. | ?2 |
| [discover.png](discover.png) | The Discover form shows the entered niche before the workflow starts. | ?6 |
| [verdict.png](verdict.png) | The verdict card shows the deterministic result and scoring details. | ?3 |
| [verdict-citations.png](verdict-citations.png) | Expanded verdict dimensions display their evidence citations. | ?3 |
| [verdict-compare.png](verdict-compare.png) | Idea history compares two stored verdicts. | ?3 |
| [challenge.png](challenge.png) | The Challenge panel shows the claim review interface. | ?6 |
| [challenge-outcome.png](challenge-outcome.png) | The Challenge outcome displays the result of the recorded review. | ?6 |
| [what-if-before.png](what-if-before.png) | The controlled UI demo shows version 1 at 68.0 (PIVOT) and a proposed change. | ?3 |
| [what-if.png](what-if.png) | The controlled UI demo shows version 2 at 70.5 (GO) after the proposed change. | ?3 |
| [insufficient-evidence.png](insufficient-evidence.png) | The verdict card displays INSUFFICIENT EVIDENCE. | ?3 |
| [retrieval.png](retrieval.png) | The retrieval figure reports Recall@5 and MRR@5 for 20 known-item queries. | ?4 |
| [finetune-training.png](finetune-training.png) | The Colab screenshot records the QLoRA training run. | ?5 |
| [finetune-comparison.png](finetune-comparison.png) | The held-out scorer benchmark compares the base, fine-tuned and hosted models. | ?5 |
