# AI usage log

## Phase 0

- Read the master and member 1 prompts, audited Windows and Ubuntu tooling, and verified Docker access to the Windows Ollama models. This established which tools could be reused.
- In response to Hamza's setup follow-up, located the prior assignment's Kind binary and checked both project PDFs for Ollama requirements. Initialized Vett with Windows uv and locked the project development tools for reproducible checks. Added a blank environment template and ignored local credentials and generated files.
- Installed and checksum-verified Kind v0.27.0 under the Git-ignored `.tools/` directory. Verified it could reach Docker Desktop from Ubuntu by listing clusters.

## Phase 1

- On Hamza's approval to proceed, implemented the Pydantic contracts, six scoring rubrics, and initial verdict configuration using the assignment's thresholds and weight presets.
- Implemented the outbound client and three scouts, corrected wildcard robots.txt processing and compressed-response handling, and ran live ingestion into an offline replay snapshot. Used the public YC OSS directory mirror for the third source.
- Added Chroma and SQLite hybrid search with lexical reranking, evidence identifiers, keyword niches, monthly trends and evidence-linked gap candidates. Drafted the 20-query retrieval gate and non-root images for the two services.
- Ran the scouts twice and verified byte-identical replay output. Replaced draft benchmark targets absent from the snapshot with targets across the three sources and verified Recall@5 of 1.00 and MRR@5 of 0.95 against the full local index.

## Phase 2 before training

- Implemented and tested the deterministic rules with the assignment's 70.5-point worked example, the hard gates, confidence and floor boundaries, sensitivity, and score-change suggestions.
- Added bounded Discover and Validate workflows, replay fixtures, SSE progress, human prompts, evidence checks and trace fallback. Kept Groq fallback on the scouts service to preserve the single external exit.
- Used Windows Ollama to draft six rubric scores for each of 65 ideas. Split by idea into 312 training rows and 78 held-out rows. Verified disjoint IDs and exported a review sheet; all held-out scores await human review.
- Wrote the GPU Colab notebook, QLoRA script, evaluation harness, and Hamza's manual guide. Built the non-root scorer and orchestrator images and smoke-tested live Ollama scoring, the allowed Groq fallback path, and SSE clarification.
- Investigated Hamza's review-sheet concern and found the batch draft prompt exposed worked examples that the model copied into unrelated reasons. Removed the examples, redrafted with Ollama, and constrained the final labels to the supplied facts. Added clearly marked hypothetical findings for numeric exercises, separate examples for the train and review splits, and real-source-only abstention cases. Exported a single-line-per-case CSV with the same review columns.
- Independently audited all 78 rows after Hamza's review. Corrected six rows whose score required stronger cross-platform evidence or whose practice finding left a conflict with the real product context. Cleared the six review flags for those edits and exported 72 unchanged human-approved labels for evaluation.
- Fixed the Colab CUDA 13.0 mismatch by updating bitsandbytes and adding a CUDA quantization check. Hamza completed the 312-row T4 run and supplied the LoRA adapter and training screenshot.
- Converted the adapter to GGUF, merged it into a separate copy of the existing Llama base, and imported the Q4_K_M model into Ollama. Compared the base, fine-tuned, and allowed Groq model on the same 72 rows. Retained the base local model as the default because the fine-tuned model had higher numeric MAE and lower citation validity on this set.

## Phase 3 before partner integration

- Built the Streamlit frontend and its gateway contract checks. Verified the UI image served its page and health endpoint as a non-root user. Verified it reports unavailable readiness while the gateway is absent.
- Added a four-service Compose core and a full integration profile. Started the core in an isolated Compose project, replayed the bundled 1,774-card snapshot and verified retrieval through the container network. The retrieval gate again reported Recall@5 of 1.00 and MRR@5 of 0.95.
- Added versioned files and worked examples for all six rubric dimensions. Prepared 20 separate calibration ideas, a tuning script, and a repeatable way to export the raw verdict input. The initial thresholds remain in effect while human idea labels are pending.
- Prepared three decision records, the screenshot checklist, Huzaima’s integration handoff and a plain DOCX report draft. Marked verification results that depend on the partner services and the Kubernetes deployment as pending.

## Member 2 Phase 1

| Date | Tool | What was requested | Changes and reason |
| --- | --- | --- | --- |
| 2026-12-04 | Codex | Read the project brief, guide, team prompts and report. Implement and verify Phase 1 from the latest `dev`. | Added PR checks, Git review guidance, a Kind and Calico bootstrap, a local registry and durable Windows execution logs. Used the existing lockfile, tests and snapshot. Set the CI retrieval thresholds to the report's recorded Recall@5 and MRR@5. |
| 2026-12-04 | Codex | Prepare the handover, report updates, and genuine evidence instructions. | Documented the manual evidence steps and created a local working report from the shared DOCX. Recorded check results separately from peer approvals and measurements that require later verification. Huzaima's review is pending. |
| 2026-12-04 | Codex | Diagnose and resume the failed Kind bootstrap while preserving completed checks. | Reproduced PowerShell binding Docker's `-p` flag to the wrapper's program argument. Corrected argument forwarding, verified the command on the existing node, and recorded the recovery in the handover and report. |
| 2026-12-04 | Codex | Diagnose and correct the first hosted PR failures without relaxing the checks. | Preserved the original failed logs, pytest XML and Trivy report. Made the read-only Ollama readiness request retry startup resets. Removed the affected legacy Chroma server from the KB build, added a runtime verification step and limited the Trivy VEX assessment to the two affected server CVEs in the verified KB image. |
| 2026-12-04 | Codex | Resume the targeted KB scan after its Windows failure. | Found that Trivy split the absolute VEX path containing the workspace space. Changed the local runner to use the repository-relative path already used by CI and resumed the scan on the verified image. |
| 2026-12-04 | Codex | Investigate the hosted retrieval ranking discrepancy and check threshold provenance. | Saved both query rankings and the hosted logs, confirmed the Windows baseline used a fresh index, compared model and runtime evidence, and prepared one fresh Linux index comparison using the cached image and the existing Ollama service. The retrieval code, benchmark and thresholds were preserved. |
| 2026-12-04 | Codex | Transfer the verified fresh Linux retrieval configuration to hosted CI. | Recorded the reproduced Recall@5 of 1.000 and MRR@5 of 0.950. Pinned the official Ollama 0.32.4 Linux image and added a version and model manifest check with runtime evidence. Kept the benchmark and strict gates unchanged. |

## Member 2 Phase 2

- December 4, 2026. Codex assisted with the gateway, PostgreSQL migrations, Redis, SSE, AgenticOps, replay and drift, Compose, CI, tests, and documentation. The implementation uses the existing UI and orchestrator contracts and the shared verdict engine. Codex used mock transports, isolated real-store tests and detached Compose probes. Student review and edits are pending.
- December 4, 2026. Huzaima reported the detached worker's successful completion. Codex checked the saved run and database evidence, preserved the 44-test result and existing scans, and updated the working report and screenshot checklist. The record distinguishes live abstentions, an unchanged challenge and insufficient drift data from fixture coverage. No student code review or edits were recorded.
- December 4, 2026. At Huzaima's request, Codex validated 18 recorded scoring requests, reproduced one original abstention, and traced the unsupported Discover claim to its citation and Critic outcome. Codex added scorer-response classification to the Phase 2 trace adapter and ran two focused contract tests with stubbed model outputs. The detached live run confirmed a retrieval cache hit and documented the remaining abstentions and rejected proposal for Hamza. Student review of the changes is pending.

## Member 2 Phase 3

- December 4, 2026. Codex assisted with Kubernetes manifests, Calico rules, authenticated data stores, Traefik, Metrics Server, Jenkins delivery and detached acceptance runners. Codex verified the Phase 2 merge, reused Kind, Docker, Ollama and the existing dataset, and retained the source and runtime evidence for development-tagged images. Codex diagnosed Traefik's initial 404 using its live informer logs and added the required read access to node metadata. Student review and manual evidence capture are pending.
- December 4, 2026. Huzaima reported both detached worker exits. Codex compared the saved stage records with the live Kubernetes Job and pod, reconciled the successful retrieval and evaluation against the replacement resource samples, and verified the existing CronJob-derived ingestion result. Codex traced the Jenkins exit to a startup disconnect, corrected readiness handling and XML encoding, and reattached to the existing controller and image. The local rehearsal uses an authenticated clarification smoke to avoid repeating completed inference. Student review and manual captures remain pending.
- December 4, 2026. Codex verified Jenkins delivery build #1 and diagnosed build #2's field-ownership conflict. Codex narrowed the failure rehearsal to a gateway image patch and rollback, then verified the intended image-pull failure and restoration in build #3. The successful delivery, original evaluation runs and infrastructure were reused. No student review or signed contribution entries were recorded.
- December 4, 2026. Huzaima reported eight hosted mypy errors. Codex annotated Jenkins startup errors and the smoke result structure, added an explicit missing-host error, and ran the hosted mypy and Ruff commands locally. A mocked check confirmed the malformed URL was rejected and the valid upgrade request was preserved. Student review is pending.

## AI integration follow-up

- December 5, 2026. Codex reproduced the retrieval and citation issues from the platform handoff, updated passage selection and role instructions, and added regression tests for preserving relevant text and literal citations. The live smoke checks scored ideas, evidence-backed discovery and challenge versioning with the existing verdict gates.
- December 5, 2026. Codex revised the Critic after Kubernetes verification exposed irrelevant but literal citations. Discover and Challenge now require the Critic to confirm relevance in context after citation verification. Recorded runs retain their original replay policy. Hamza reviewed the calibration labels, and the sweep selected the existing thresholds and weights.
- December 6, 2026. Codex added a competition citation check and tightened the Critic instructions after a Kubernetes challenge accepted a generic marketing benefit. A regression checks that the reported excerpt keeps the verdict unchanged and a concrete competing capability advances it.
- December 6, 2026. Codex updated the competition check to use the specific challenged feature as context, verified the local merged model import, and configured Kubernetes to select the trained scorer separately from the debate model.

## AgenticOps drift baseline repair

- December 5, 2026. Huzaima asked Codex to verify and publish the AgenticOps drift-baseline repair. Codex confirmed that the trace mount masked the bundled baseline, used a separate image directory for the baseline, and added a mounted-path regression check to the AgenticOps image job. In an isolated container test, the drift route measured the packaged 1,774-card baseline against fixture KB responses. A second container read the same trace from PostgreSQL and the mounted JSONL file. Ruff and Actionlint passed. Peer review is pending.
