# Member 2 implementation handover

## Git and phase

- Repository `m-hamza-atif/Vett`
- Branch `feat/member2-platform-24i-3014` based on the fetched `origin/dev`
- Starting commit `26061bd8aad285b18da9f7b926e4e8f10d16d649`
- Configured author `huzaimamalik <i243014@isb.nu.edu.pk>`
- Phase 1 implementation and local verification are complete. Read `.artifacts/member2/state/phase1-publication.json` for the exact published commit SHA, branch, push and PR status. The intended PR base is `dev`.

## Implemented

| Area | Files and decisions |
| --- | --- |
| Git review and evidence | `.github/pull_request_template.md`, `docs/member2/GITHUB.md`, `docs/screenshots/checklist.md` |
| PR checks | `.github/workflows/pr-checks.yml`, `scripts/member2/ci_images.py`, `eval/retrieval/test_retrieval.py`. The existing application lock and snapshot drive the tests. The retrieval job provisions Ollama and checks the reported baseline of 1.000 Recall@5 and 0.950 MRR@5. The gateway and AgenticOps become mandatory in the image matrix and regression suite when their sources are introduced. |
| Kind, Calico and registry | `k8s/kind-config.yaml`, `k8s/kustomization.yaml`, `k8s/namespace.yaml`, `k8s/local-registry.yaml`, `scripts/member2/Initialize-Kind.ps1`. The cluster uses one control-plane node, a project kubeconfig, and a loopback registry. |
| Local execution and configuration | `scripts/member2/Start-Phase1.ps1`, `docs/member2/PLATFORM.md`, `.env.example`, `.gitignore`, `.dockerignore`. Logs, generated documents, model caches and kubeconfig are ignored. The existing env template gained the Compose `TRACE_DIR` declaration. |
| Shared references | `README.md`, `docs/ai_usage_log.md`. The original report, screenshots and existing three ADRs are retained. |
| Cumulative Word report | `.artifacts/member2/evidence/Vett_Member2_Working_Report.docx`. Added Phase 1 details and actual offline results to the delivery section and updated Member 2's contribution entry. Required approvals, metrics and deployment results remain pending in the draft. |

## Verification and continuation

| Result | Check | Recorded result |
| --- | --- | --- |
| PASS | `uv sync --locked` | `phase1-dependencies-151cadad` exited 0. |
| PASS | `uv run --locked ruff check .` | All checks passed. |
| PASS | `uv run --locked mypy schemas services jobs/evaluation/tune_verdict.py eval/retrieval scripts` | No issues in 24 source files. |
| PASS | `uv run --locked pytest -q jobs/evaluation` | 30 passed using an isolated pytest temp directory. |
| PASS | `actionlint -no-color .github/workflows/pr-checks.yml` | Workflow validation exited 0. |
| PASS | `kubectl kustomize k8s` and kubeconform 1.34 schema validation | Two valid resources. |
| PASS | Isolated invalid-manifest proof | Kubeconform exited 1 and rejected `invalidDemoField`. The output is in `.artifacts/member2/evidence/kubeconform-demo-failure.txt`. Hosted demo evidence is pending. |
| PASS | Local Ollama embedding model provisioning | The running Ollama endpoint confirmed the `nomic-embed-text` pull. |
| PASS | `uv run --locked pytest -q -s eval/retrieval` | 20 queries. Recall@5 1.000 and MRR@5 0.950. Pytest reported 1 passed in 157.24 s. |
| FAIL | First Kind bootstrap | The initial PowerShell wrapper consumed a native Docker flag. The wrapper was corrected and its argument forwarding verified. |
| FAIL | Resumed Kind bootstrap | `phase1-platform-dd02e11e` exited 1 after creating the Vett control-plane node and joining the registry to the Kind network. |
| PASS | Focused PowerShell recovery check | Reproduced PowerShell treating Docker's `-p` flag as an abbreviation for the wrapper's `-Program` parameter. Removed named binding from the wrapper and verified that the corrected `mkdir -p` created the registry configuration directory inside the existing node. The cluster API responded. |
| PASS | Corrected Kind bootstrap | `phase1-platform-20dfc5b3`, PID 22248, exited 0 at 19:06:05 PKT on December 4, 2026. The Kubernetes v1.34.3 control plane was Ready, the Calico v3.33.1 node was 1/1 Running, and `idea-validator` was Active. The probe pulled its image from `localhost:5001` and resolved `kubernetes.default.svc.cluster.local` through CoreDNS. |
| FAIL | First hosted PR run | Seven checks passed and three failed. The offline step itself passed all 30 tests. The two independently failing jobs were the KB scan and the Ollama startup step. The aggregate Docker check inherited the sole failing matrix job. |

Offline checks are recorded in `.artifacts/member2/state/phase1-checks-9bd8d768.json` with JUnit XML in `.artifacts/member2/results/phase1-checks-9bd8d768/pytest.xml`. The initial offline run logged the Windows pytest temp permission issue and type checks over optional training dependencies. The rerun used the intended runtime scope and a workspace-local temp directory.

`phase1-platform-5b275383` exited 1 because of its initial cluster stage. Its retrieval, model and schema stages passed. Retrieval JUnit XML is in `.artifacts/member2/results/phase1-platform-5b275383/retrieval.xml`. PID 6976 for `phase1-platform-dd02e11e` exited 1 at 18:55:34 PKT on December 4, 2026. Its stderr shows Kind completed cluster creation and PowerShell then tried to invoke `/etc/containerd/certs.d/localhost:5001` as a program. The correction in `scripts/member2/Initialize-Kind.ps1` passes native arguments through unchanged. The corrected run resumes from `phase1-platform-dd02e11e` and reuses the running Vett registry, pinned node image, and existing Vett control plane. State JSON is under `.artifacts/member2/state/` and stdout and stderr are under `.artifacts/member2/logs/`. The [platform runbook](PLATFORM.md) provides monitoring, stop and resume commands.

Final cluster evidence is in `.artifacts/member2/results/phase1-platform-20dfc5b3/nodes.txt`, `.artifacts/member2/logs/phase1-platform-20dfc5b3.stdout.log` and `.artifacts/member2/state/phase1-platform-20dfc5b3.json`. The working DOCX records the verified foundation and recovery. Earlier successful checks were retained from their original runs.

## Hosted CI correction

- The [original Actions run](https://github.com/m-hamza-atif/Vett/actions/runs/47351859830) verified commit `48bb18f5b96b526a80044df5d80f3febdd791f8e`. Its run metadata, failed job excerpts, original Trivy JSON and passing 30-test JUnit report are preserved under `.artifacts/member2/evidence/actions-47351859830/`. Capture the failed-run screenshot using this link while the job logs are available.
- The Docker build succeeded. Trivy found CVE-2026-45829 and CVE-2026-45833 against `chromadb==1.5.9`. PyPI lists 1.5.9 as its latest release and both advisories list no patched release. The KB image build removes Chroma's legacy Python server and its ASGI launcher before copying the final environment. The KB still uses the embedded persistent client and the same retrieval and Ollama configuration. CI checks the modules are absent and verifies embedded vector persistence and lookup before scanning. The scoped OpenVEX assessment records physical removal for those two CVEs and that exact package version. Other critical findings still fail the scan. [CVE-2026-45829](https://github.com/advisories/GHSA-f4j7-r4q5-qw2c) · [CVE-2026-45833](https://github.com/advisories/GHSA-36p7-vc44-83pf) · [ChromaDB release](https://pypi.org/project/chromadb/)
- The hosted Ollama startup request exited 56 on a connection reset before the embedding pull. CI now retries startup transport errors within a fixed budget and requires a successful readiness response. The model, snapshot and quality thresholds are unchanged. A local loopback test reproduced exit 56 with the original probe and confirmed the corrected probe recovered and required HTTP success. The workflow passed Actionlint and the image check passed targeted Ruff and mypy.
- Hamza's review scope includes `services/kb_analyst/Dockerfile`, the image assertion and the two-CVE VEX document. Preserve the service interface and existing index. The KB service source and lockfile are unchanged.
- The KB image build and embedded Chroma check passed in `phase1-ci-repair-6fd61def`. Trivy split the Windows absolute `TRIVY_VEX` path at the workspace space and tried to open `E:\SCD`. The scanner aborted while loading VEX, before producing a report. Using the same repository-relative VEX path as hosted CI, `phase1-ci-repair-b12ee69b` resumed only the scan on the original image and exited 0. Its [local report](../../.artifacts/member2/results/phase1-ci-repair-b12ee69b/trivy.json) records both exact `chromadb==1.5.9` findings as `vulnerable_code_not_present` and has zero remaining critical findings. Both runs have persistent state and logs under `.artifacts/member2/`.

## Hosted retrieval discrepancy

- [Run 47357077538](https://github.com/m-hamza-atif/Vett/actions/runs/47357077538) on `bcd05ebdfdedb3101fdb98e5783ab837b0651642` passed nine of ten checks. Ollama startup, model provisioning and the offline test step passed. The 20-query retrieval check finished in 355.08 s with Recall@5 0.950 and MRR@5 0.858. Compared with the fresh Windows results, Streamlit moved from rank 1 to a miss, D3 and Rippling from rank 1 to rank 3, and Dropbox from rank 2 to rank 1. Airbnb was rank 2 in both. The complete artifacts, log and paired rankings are in `.artifacts/member2/evidence/actions-47357077538/`.
- The local 1.000/0.950 measurement used a fresh pytest index. Both SQLite files were created at 18:48:57 PKT, inside that run's unique temp directory, and the index holds all 1,774 cards. The hosted benchmark also used a fresh pytest index. Snapshot, benchmark queries, lockfile and KB source are identical Git blobs between the measured revisions. ChromaDB 1.5.9, NumPy 2.5.5 and httpx 0.29.0 are locked in both environments. Windows used Python 3.12.10 and SQLite 3.49.1. Hosted CI used Python 3.12.3 and did not log SQLite's version.
- Hosted Ollama reported 0.13.1. The current local endpoint for the model installation dated to the baseline run reports 0.32.4. The original local log did not record the daemon version. Hosted model content and config layer prefixes match the current registry manifest, whose complete SHA-256 matches the local model digest. Hosted logs did not record a full model manifest digest. Both runs use 64-card embedding batches, cosine HNSW, SQLite FTS5 and the same fusion and rerank parameters. Final score ties use the evidence ID. Candidate ordering from HNSW or equal FTS5 scores could still vary across builds. The runtime version difference is a testable cause, and the two original runs alone cannot attribute the ranking differences to it.
- The instructor requires at least 20 measured queries and a gate that enforces the project baseline (`Project.pdf` p. 3 and `Project_Guide.pdf` p. 5). Hamza's original test at `26061bd` and README set 0.800 Recall@5 and 0.650 MRR@5 as pass floors. Member 2 set CI to the reported local measurements of 1.000 and 0.950. The source documents and history contain no agreement to use those measurements as cross-platform minima. Provisionally retain the active gate while testing alignment. If aligned results still vary, ask both teammates to approve the original documented floors as the regression gate and retain 1.000/0.950 as the measured reference. Review any tighter floor using evidence from the pinned hosted environment.
- The fresh Linux comparison `phase1-retrieval-parity-7ac9f590` exited 0. It reproduced Recall@5 1.000 and MRR@5 0.950 in 76.46 s and all 20 ranks matched the saved Windows run. Streamlit, D3 and Rippling ranked first. The cached Linux KB image used Python 3.12.16, SQLite 3.46.1, ChromaDB 1.5.9, NumPy 2.5.5 and httpx 0.29.0. It called the existing Ollama 0.32.4 endpoint with model manifest SHA-256 `0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f`. The state, runtime manifest, rankings and metrics are under `.artifacts/member2/state/phase1-retrieval-parity-7ac9f590.json` and `.artifacts/member2/results/phase1-retrieval-parity-7ac9f590/`.
- Hosted retrieval now uses the official Ollama 0.32.4 Linux amd64 image pinned at `sha256:0ab10b9b9dc5f50d30dc61aec25e3316822ca22cf0f27d4e98d74cc7dedd7c80`. It retains `nomic-embed-text`, verifies its recorded manifest digest and the daemon version before running retrieval, and publishes `retrieval-runtime.json` with the observed versions. The thresholds remain 1.000 Recall@5 and 0.950 MRR@5. The parity test used the existing local Ollama process from a Linux client. The hosted daemon will run in a separate Linux container on GitHub, with a different CPU and Python/SQLite build. The evidence supports alignment and does not isolate Ollama as the sole cause.
- Actionlint and Bash syntax checks passed. The exact runtime guard accepted the verified local daemon and model, and rejected a mismatched digest. The results are saved as `.artifacts/member2/results/phase1-retrieval-parity-7ac9f590/ci-runtime-guard-verification.json`. Hosted execution remains pending.

## Configuration and manual checkpoints

- Phase 1 runtime needs Docker Desktop in Linux mode, Windows PowerShell, Python 3.12, uv, kubectl and an Ollama endpoint. The cluster bootstrap can install the pinned Windows x64 Kind binary when Kind is absent.
- For Phase 2 Compose, put `POSTGRES_PASSWORD`, `VETT_POSTGRES_DSN` and `JWT_SECRET` in the ignored `.env`. Only scouts should receive `GROQ_API_KEY`. Keep the configured Docker Desktop Ollama host, default `llama3.2:3b` and `nomic-embed-text`. Prepare the gateway tests under `jobs/evaluation/test_gateway*.py` and AgenticOps tests under `jobs/evaluation/test_agentops*.py`.
- Follow [GitHub review and evidence](GITHUB.md) for the task issue, required checks, administrator actions, and isolated demo PRs. Huzaima takes screenshots from the [capture checklist](../screenshots/checklist.md). Capture the unresolved conflict before pushing the resolution and the failed Actions job before closing its demo PR.
- Phase 2 starts after the Phase 1 PR is reviewed and merged into `dev`. Phase 3 requires all seven services integrated and reviewed. Preserve Hamza's verdict configuration until he supplies agreed values. All platform deployment measurements, Jenkins runs, full-stack evidence, human labels and signatures remain pending.

## Next action

Read `.artifacts/member2/state/phase1-publication.json` for the retrieval correction SHA and new Actions run. Confirm that the hosted runtime artifact reports the expected identity and that the unchanged retrieval gate passes. Begin Phase 2 only after PR #1 is reviewed and merged into `dev`.
