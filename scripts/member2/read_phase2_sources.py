"""Extract instructor text for local reference without editing the supplied documents."""
import sys
from pathlib import Path

from pypdf import PdfReader  # type: ignore[import-not-found]

destination = Path(sys.argv[1])
for name in ("Project.pdf", "Project_Guide.pdf"):
    pages = PdfReader(Path("../initial docs") / name).pages
    text = "\n\n".join(f"Page {i}\n{page.extract_text() or ''}" for i, page in enumerate(pages, 1))
    (destination / (name + ".txt")).write_text(text, encoding="utf-8")
