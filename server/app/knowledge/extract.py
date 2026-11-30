"""Turn uploaded files into plain text."""
from __future__ import annotations

import io
import re
from pathlib import Path

SUPPORTED = (".pdf", ".txt", ".md", ".markdown", ".csv", ".docx", ".html", ".htm")
MAX_BYTES = 25 * 1024 * 1024


class ExtractError(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ExtractError("file is larger than 25 MB")
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        text = _pdf(data)
    elif ext == ".docx":
        text = _docx(data)
    elif ext in (".html", ".htm"):
        text = re.sub(r"<[^>]+>", " ", _decode(data))
    elif ext in SUPPORTED:
        text = _decode(data)
    else:
        raise ExtractError(f"unsupported file type {ext or '(none)'}; use {', '.join(SUPPORTED)}")
    text = tidy(text)
    if not text:
        raise ExtractError("no readable text found (scanned PDFs need OCR first)")
    return text


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join hyphenated line breaks
    text = re.sub(r"\n{3,}", "\n\n", text)
    return "\n".join(line.strip() for line in text.split("\n")).strip()


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="ignore")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="ignore")


def _pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ExtractError("pypdf is not installed") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # noqa: BLE001
        raise ExtractError(f"could not read PDF: {exc}") from exc
    return "\n\n".join(p for p in pages if p.strip())


def _docx(data: bytes) -> str:
    try:
        import docx  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ExtractError("python-docx is not installed (pip install python-docx)") from exc
    document = docx.Document(io.BytesIO(data))
    return "\n\n".join(p.text for p in document.paragraphs if p.text.strip())
