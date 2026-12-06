"""Verify the packaged KB retains embedded retrieval and lacks Chroma's Python server."""

from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from chromadb.api.types import PyEmbeddings

from services.kb_analyst.src.store import KnowledgeBase


def main() -> None:
    for module in ("chromadb.server", "chromadb.app"):
        if find_spec(module) is not None:
            raise SystemExit(f"Legacy Chroma server module is present: {module}")

    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        kb = KnowledgeBase(directory, "http://127.0.0.1:11434", "nomic-embed-text")
        try:
            embeddings: PyEmbeddings = [[1.0, 0.0], [0.0, 1.0]]
            kb.vectors.upsert(ids=["relevant", "other"], embeddings=embeddings)
            if not (directory / "chroma" / "chroma.sqlite3").is_file():
                raise SystemExit("Chroma did not create its persistent database.")
            results = kb.vectors.query(query_embeddings=[1.0, 0.0], n_results=1)
            if results["ids"] != [["relevant"]]:
                raise SystemExit("Embedded vector retrieval check failed.")
        finally:
            kb.db.close()
    print("Legacy Chroma Python server absent. Embedded vector persistence and retrieval passed.")


if __name__ == "__main__":
    main()
