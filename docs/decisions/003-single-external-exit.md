# ADR 003 · Single external network exit

**Status:** Implemented in service code and Kubernetes manifests. See Phase 3 execution evidence for observed enforcement.

The scouts service owns public HTTP fetching and the fixed hosted model endpoint. Public fetching checks the domain and robots rules, applies rate limits, caches responses, and cleans external text. The hosted scorer call goes through the same outbound client to Groq's fixed endpoint. Other services call internal APIs and the configured local Ollama host.

Centralizing egress gives one place to review allowed external destinations and handle provider credentials. Retrieved text is untrusted throughout the workflow. The Critic verifies citation IDs and quotes before accepting evidence-backed objections.

The Kubernetes policy defaults to denying ingress and egress. It permits CoreDNS and named peers on the required ports. Three application workloads and the evaluation Job can reach the single verified Windows Ollama address on TCP 11434. Only the scouts Deployment can reach public IPv4 addresses over HTTP(S). The scheduled ingestion pod calls scouts and the KB internally. Enforcement is checked from the real workloads against one resolved destination, with positive HTTPS and denied TCP outcomes recorded separately.
