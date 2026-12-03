# ADR 003 · Single external network exit

**Status:** Implemented in service code. Kubernetes enforcement awaits the deployment.

The scouts service owns public HTTP fetching and the fixed hosted model endpoint. Public fetching checks the domain and robots rules, applies rate limits, caches responses, and cleans external text. The hosted scorer call goes through the same outbound client to Groq's fixed endpoint. Other services call internal APIs and the configured local Ollama host.

Centralizing egress gives one place to review allowed external destinations and handle provider credentials. Retrieved text is untrusted throughout the workflow. The Critic verifies citation IDs and quotes before accepting evidence-backed objections.

The Kubernetes namespace needs default-deny egress, scoped DNS and service traffic, access to the local Ollama host for the expected workloads, and external egress for scouts. NetworkPolicy enforcement must be demonstrated on the configured CNI.
