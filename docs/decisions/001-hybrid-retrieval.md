# ADR 001 · Hybrid retrieval with lexical reranking

**Status:** Implemented and tested on the Phase 1 snapshot.

`kb-analyst` embeds evidence with Ollama and stores vectors in Chroma. SQLite FTS5 provides BM25 ranking and stores card metadata. Reciprocal rank fusion combines the candidate lists. A lexical overlap reranker adjusts the fused scores, and citation IDs preserve the original card and chunk.

Demand evidence often uses different terms for the same problem. BM25 also helps with product names and exact technical terms. The locked snapshot and 20 known-item queries allow repeatable comparison. Against the 1,774-card snapshot, Recall@5 was 1.00 and MRR@5 was 0.95. The benchmark measures known-item retrieval on this corpus.

Updating a card requires consistent SQLite and Chroma writes. The store serializes updates within one process and skips unchanged cards. Deployment uses one writer for the persisted index. Running the quality gate needs the snapshot and an Ollama endpoint with `nomic-embed-text`.
