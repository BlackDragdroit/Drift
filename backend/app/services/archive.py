"""Bundle a subject's PDFs into one ZIP for download to the learner's device."""

from __future__ import annotations

import re
import tempfile
import zipfile
from pathlib import Path

from app.models.document import Document

MAX_FILES = 200
_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def safe_name(title: str, fallback: str = "document") -> str:
    """A file name that is valid on Windows, macOS and Linux, without the extension."""
    name = _UNSAFE.sub(" ", title).strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:120].rstrip(" .") or fallback


def pdf_name(doc: Document) -> str:
    stem = doc.title or Path(doc.filename).stem
    return safe_name(stem, f"document-{doc.id}") + ".pdf"


def zip_documents(docs: list[Document], root: Path) -> Path:
    """Write the documents into a temporary ZIP (named by title, duplicates numbered).

    PDFs barely compress, so entries are stored. Missing files are skipped. The caller deletes
    the returned file once it has been sent.
    """
    tmp = tempfile.NamedTemporaryFile(prefix="drift-", suffix=".zip", delete=False)
    tmp.close()
    used: set[str] = set()
    with zipfile.ZipFile(tmp.name, "w", compression=zipfile.ZIP_STORED) as zf:
        for doc in docs:
            src = root / doc.path
            if not src.is_file():
                continue
            name = pdf_name(doc)
            stem, n = name[:-4], 2
            while name.lower() in used:
                name, n = f"{stem} ({n}).pdf", n + 1
            used.add(name.lower())
            zf.write(src, name)
    return Path(tmp.name)
