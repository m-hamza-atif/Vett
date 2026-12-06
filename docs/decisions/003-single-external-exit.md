# ADR 003 ? Single external network exit

**Status** Implemented in Kubernetes and verified on the deployed platform. [Phase 3 evidence](../member2/PHASE3.md)

**Context** The system needs public evidence and a hosted scoring fallback. Most workloads need only internal APIs, DNS or local Ollama.

**Options** Allow public connections from each service that needs them, or route public HTTP and hosted scoring through scouts.

**Decision** Use scouts as the only application workload with public HTTP(S) egress. Its client applies domain and robots checks, rate limits, caching and cleanup to public fetching, and sends fallback scoring to the fixed Groq endpoint. Kubernetes uses default-deny policies and allows DNS, named peers and the verified local Ollama address where needed.

**Why** One outbound client centralizes destination review and provider credentials. Verification against the same resolved public destination recorded allowed HTTPS from scouts and a denied TCP connection from the orchestrator. [Saved verification](../screenshots/network-policy-blocked.png)

**Cost** Public requests depend on scouts. Changes to internal peers, ports or the host Ollama address require coordinated NetworkPolicy and runtime configuration updates.

**AI use** The AI-usage log records assistance preparing the decision records, implementing outbound controls and verifying Calico. [AI-usage log](../ai_usage_log.md)
