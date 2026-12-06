# ADR 001 ? Hybrid retrieval with lexical reranking

**Status** Implemented and tested on the Phase 1 snapshot.

**Context** Demand evidence often uses different terms for the same problem. Product names and exact technical terms also matter.

**Options** Vector search, BM25 keyword search, or hybrid search with reranking.

**Decision** Embed with Ollama and store vectors in Chroma. Use SQLite FTS5 for BM25 and card metadata. Combine the candidate lists with reciprocal rank fusion, then apply a lexical-overlap reranker. Citation IDs retain the source card and chunk.

**Why** Vector similarity finds related wording and BM25 supports exact terminology. The locked 1,774-card snapshot and 20 known-item queries produced Recall@5 1.00 and MRR@5 0.95 for the implemented hybrid system.

**Cost** Card updates must stay consistent across SQLite and Chroma. The deployable store serializes updates within one process and skips unchanged cards. The gate needs the snapshot and an Ollama endpoint serving `nomic-embed-text`.

**AI use** The AI-usage log records assistance preparing the decision records and implementing and verifying retrieval. [AI-usage log](../ai_usage_log.md)
