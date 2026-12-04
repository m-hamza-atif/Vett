# GitHub review and evidence

## Required checks and peer review

1. Open a task issue for each implementation PR and link it with `Closes #<issue>`. Work from a feature branch based on the latest `origin/dev` and link the peer reviewer. Project issues and Actions runs appear on the [Vett repository](https://github.com/m-hamza-atif/Vett).
2. Run the Phase 1 PR against `dev` so GitHub registers the check names. Have a repo administrator open [Vett branch settings](https://github.com/m-hamza-atif/Vett/settings/branches), then select **Add rule** and enter `main` for the branch name pattern.
3. Enable **Require a pull request before merging** and **Require approvals**, with **1** approval. Enable **Dismiss stale pull request approvals when new commits are pushed** and **Do not allow bypassing the above settings**. Leave force pushes and deletions disabled. Enable **Require status checks to pass before merging** and **Require branches to be up to date before merging**. Select the following check names with **GitHub Actions** as the source and save the rule. If GitHub has yet to list them, complete a workflow run first and have the administrator return to the screen.

   - `lint-and-type`
   - `unit-and-gate-tests`
   - `docker-build-and-scan`
   - `k8s-manifest-validate`

4. After the first green Phase 1 PR, apply the same checks and review settings to `dev` so subsequent implementation PRs are gated. If Huzaima cannot access the settings, Hamza or another repo admin with permission to edit branch protection must save both rules.
5. Have the other team member review the current revision, approve it, and complete the reviewed merge. For Phase 1 go to the implementation PR's Checks tab and record the run URL and tested commit displayed there. [GitHub branch protection instructions](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/managing-a-branch-protection-rule)

The build check aggregates the five application image builds and their Trivy scans. When a gateway or AgenticOps service directory is added, the PR must contain its Dockerfile and matching `jobs/evaluation/test_gateway*.py` or `test_agentops*.py` tests. The service is also required if it exists at the PR base, so removal of its directory fails the check. CI provisions `nomic-embed-text`, embeds the full checked-in snapshot and enforces the baseline of Recall@5 1.000 and MRR@5 0.950. The remaining local evaluator defaults are 0.800 and 0.650. Mypy checks shared schemas, services, calibration, retrieval and platform scripts. Pytest runs the offline application and evaluation suite. The optional QLoRA job has its own Colab environment.

## Publish Phase 1 after author approval

From the feature branch, replace `<issue>` with the number of the task issue. Review the staged files before committing. Use the existing Git and GitHub credentials. If the CLI cannot create the PR after a successful push, open the [GitHub compare page](https://github.com/m-hamza-atif/Vett/compare/dev...feat/member2-platform-24i-3014?expand=1).

```powershell
git fetch origin
git status --short --branch
git config --get user.name
git config --get user.email
git log -1 --oneline origin/dev
git diff --check
git add .dockerignore .env.example .gitignore .github README.md docs/ai_usage_log.md docs/member2 docs/screenshots/checklist.md eval/retrieval/test_retrieval.py k8s scripts/member2
git diff --cached --check
git diff --cached --stat
git diff --cached
git commit -m "feat(platform): establish CI pipeline and Kubernetes foundation"
git push -u origin feat/member2-platform-24i-3014
gh pr create --repo m-hamza-atif/Vett --base dev --head feat/member2-platform-24i-3014 --reviewer m-hamza-atif
```

Fill the PR template with `Closes #<issue>`, the verified local results and any checks still pending. After opening it, run `gh pr checks --repo m-hamza-atif/Vett <PR>` and record the real PR link and check outcomes.

## Intentional merge conflict

Use a clean working tree after publishing Phase 1 and a linked demonstration issue. These commands make conflicting edits to the same documentation line on isolated branches. Use fresh names if these demo branches already exist.

```powershell
git fetch origin
git switch -c demo/conflict-seed origin/dev
New-Item -ItemType Directory -Force docs/member2 | Out-Null
'Peer review demo: baseline' | Set-Content -Encoding ascii docs/member2/demo-conflict.md
git add docs/member2/demo-conflict.md
git commit -m "docs(demo): seed the conflict exercise"
git switch -c demo/conflict-base
'Peer review demo: base proposal' | Set-Content -Encoding ascii docs/member2/demo-conflict.md
git add docs/member2/demo-conflict.md
git commit -m "docs(demo): write the base proposal"
git push -u origin demo/conflict-base
git switch -c demo/conflict-topic demo/conflict-seed
'Peer review demo: topic proposal' | Set-Content -Encoding ascii docs/member2/demo-conflict.md
git add docs/member2/demo-conflict.md
git commit -m "docs(demo): write the topic proposal"
git push -u origin demo/conflict-topic
Start-Process 'https://github.com/m-hamza-atif/Vett/compare/demo/conflict-base...demo/conflict-topic?expand=1'
```

Open the demonstration PR and capture `merge-conflict.png` while GitHub displays the conflict. Resolve the conflict on the topic branch and request peer review on the demonstration PR.

```powershell
git merge demo/conflict-base
'Peer review demo: reviewed base and topic proposals' | Set-Content -Encoding ascii docs/member2/demo-conflict.md
git add docs/member2/demo-conflict.md
git commit -m "docs(demo): resolve the demonstration conflict"
git push
```

Capture `merge-conflict-resolved.png` after GitHub reports the conflict is resolved. The other member can merge the demonstration PR into `demo/conflict-base`.

## Failing and successful Actions evidence

Use the green Phase 1 PR run as the successful evidence. To produce a genuine failing check on an isolated PR, create the demo base from the commit that contains this workflow and change only the Namespace manifest on a demo head branch.

```powershell
git switch -c demo/ci-base feat/member2-platform-24i-3014
git push -u origin demo/ci-base
git switch -c demo/ci-failure
(Get-Content -Raw k8s/namespace.yaml) -replace 'kind: Namespace', "kind: Namespace`ninvalidDemoField: true" |
    Set-Content -Encoding ascii k8s/namespace.yaml
git add k8s/namespace.yaml
git commit -m "test(ci): demonstrate manifest validation failure"
git push -u origin demo/ci-failure
Start-Process 'https://github.com/m-hamza-atif/Vett/compare/demo/ci-base...demo/ci-failure?expand=1'
```

Open the demo PR. In its **Checks** tab, open the `k8s-manifest-validate` job and capture the failing output after it completes. Save the run URL. To archive CI logs from an authenticated terminal, set `$runId` to the numeric ID from the Actions run URL and run the following command.

```powershell
gh run view $runId --repo m-hamza-atif/Vett --log-failed |
    Out-File ".artifacts/member2/evidence/actions-$runId-failed.txt" -Encoding utf8
```

Close the demo PR after collecting the evidence. Run `git switch feat/member2-platform-24i-3014` to return to the implementation branch. [Vett Actions runs](https://github.com/m-hamza-atif/Vett/actions)
