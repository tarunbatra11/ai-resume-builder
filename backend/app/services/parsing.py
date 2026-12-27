from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ExtractedDocument:
    text: str = ""
    pages: list[str] = field(default_factory=list)
    page_count: int = 0
    status: str = "unreadable"  # complete | partial | unreadable
    skipped_sections: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def _alnum_len(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]", text or ""))


def _read_bytes(source: str | Path | bytes) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    return Path(source).read_bytes()


def _extract_pdf(source: str | Path | bytes) -> ExtractedDocument:
    data = _read_bytes(source)
    errors: list[str] = []
    pages: list[str] = []
    skipped: list[str] = []
    meta: dict[str, Any] = {}

    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=data, filetype="pdf")
        meta["engine"] = "pymupdf"
        if doc.needs_pass:
            return ExtractedDocument(status="unreadable", errors=["This PDF is password protected. Remove the password and try again, or paste the text."], meta=meta)
        meta["page_count"] = doc.page_count
        page_info = []
        for i, page in enumerate(doc):
            txt = page.get_text("text", sort=True) or ""
            pages.append(txt)
            blocks = page.get_text("blocks") or []
            page_info.append({"page": i + 1, "chars": _alnum_len(txt), "blocks": len(blocks), "rect": [page.rect.width, page.rect.height]})
        meta["pages"] = page_info
        doc.close()
    except Exception as exc:  # pragma: no cover - fallback path
        errors.append(f"Primary PDF reader failed: {exc}")
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                return ExtractedDocument(status="unreadable", errors=["This PDF is password protected. Remove the password and try again, or paste the text."], meta={"engine": "pypdf"})
            meta["engine"] = "pypdf"
            meta["page_count"] = len(reader.pages)
            for i, page in enumerate(reader.pages):
                txt = page.extract_text() or ""
                pages.append(txt)
            meta["pages"] = [{"page": i + 1, "chars": _alnum_len(t), "blocks": 0} for i, t in enumerate(pages)]
        except Exception as exc2:
            return ExtractedDocument(status="unreadable", errors=[f"Could not read this PDF: {exc2}"], meta=meta)

    page_count = len(pages)
    meta["page_count"] = page_count
    counts = [_alnum_len(p) for p in pages]
    total = sum(counts)
    if total < 25:
        return ExtractedDocument(
            status="unreadable",
            pages=pages,
            page_count=page_count,
            errors=["No selectable text was found. This file may be a scanned image or text stored as outlines. Try retrying, paste the text, or enter details manually."],
            meta=meta,
        )
    empty_pages = [i + 1 for i, c in enumerate(counts) if c < 10]
    non_empty = [i for i, c in enumerate(counts) if c >= 10]
    # Pages with no text after the last content page are blank, not unreadable.
    trailing_blank = []
    if non_empty:
        last_content = max(non_empty)
        trailing_blank = [p for p in empty_pages if p - 1 > last_content]
        missing_content_pages = [p for p in empty_pages if p - 1 < last_content and len(pages) > 1 and p - 1 not in (0,)]
    else:
        missing_content_pages = empty_pages
    if missing_content_pages:
        skipped.append("Page(s) " + ", ".join(str(p) for p in missing_content_pages) + " had no readable text (possibly scanned images)")
    text = "\n".join(p.strip() for p in pages if p.strip())
    status = "partial" if skipped else "complete"
    return ExtractedDocument(
        text=text,
        pages=[p.strip() for p in pages],
        page_count=page_count,
        status=status,
        skipped_sections=skipped,
        errors=errors,
        meta=meta,
    )


def _extract_docx(source: str | Path | bytes) -> ExtractedDocument:
    data = _read_bytes(source)
    try:
        import docx
        from docx.document import Document as DocxDocument
    except Exception as exc:  # pragma: no cover
        return ExtractedDocument(status="unreadable", errors=[f"DOCX reader unavailable: {exc}"])

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        return ExtractedDocument(status="unreadable", errors=[f"Could not read this DOCX file. It may be corrupted or not a Word document. ({exc})"])

    skipped: list[str] = []
    meta: dict[str, Any] = {"engine": "python-docx", "page_count": 1}
    header_footer_parts: list[str] = []
    for section in document.sections:
        try:
            for p in section.header.paragraphs:
                if p.text.strip():
                    header_footer_parts.append(p.text.strip())
            for t in section.header.tables:
                for row in t.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        header_footer_parts.append(" | ".join(cells))
            for p in section.footer.paragraphs:
                if p.text.strip():
                    header_footer_parts.append(p.text.strip())
        except Exception:
            pass

    para_parts: list[str] = []
    for p in document.paragraphs:
        t = p.text.replace("\t", " ").strip()
        if t:
            para_parts.append(t)

    table_parts: list[str] = []
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                ct = " ".join(cell.text.split())
                if ct and (not cells or cells[-1] != ct):
                    cells.append(ct)
            if cells:
                table_parts.append(" | ".join(cells))

    # Text boxes are not exposed by python-docx; read them from the XML.
    textbox_parts: list[str] = []
    try:
        from docx.oxml.ns import qn

        for tb in document.element.body.iter(qn("w:txbxContent")):
            texts = [t.text for t in tb.iter(qn("w:t")) if t.text and t.text.strip()]
            if texts:
                textbox_parts.append(" ".join(texts).strip())
    except Exception:
        pass

    image_count = len(getattr(document, "inline_shapes", []) or [])
    meta["images"] = image_count
    meta["tables"] = len(document.tables)
    meta["paragraphs"] = len(para_parts)

    body_text = "\n".join(para_parts)
    total_alnum = _alnum_len(body_text + " ".join(table_parts) + " ".join(textbox_parts) + " ".join(header_footer_parts))
    if total_alnum < 25:
        return ExtractedDocument(status="unreadable", errors=["No readable text was found in this DOCX file. Try retrying, paste the text, or enter details manually."], meta=meta)

    chunks: list[str] = []
    if header_footer_parts:
        chunks.extend(header_footer_parts)
    if para_parts:
        chunks.extend(para_parts)
    if table_parts:
        chunks.extend(table_parts)
        skipped.append("Table layout (table text was read row by row and added after the main text — verify the order)")
    if textbox_parts:
        chunks.extend(textbox_parts)
        skipped.append("Text boxes (extracted separately — verify placement)")
    if image_count and not para_parts and not table_parts:
        skipped.append("Images only")
    text = "\n".join(chunks)
    status = "partial" if skipped else "complete"
    return ExtractedDocument(
        text=text,
        pages=[text],
        page_count=1,
        status=status,
        skipped_sections=skipped,
        errors=[],
        meta=meta,
    )


def extract_document(source: str | Path | bytes, fmt: str) -> ExtractedDocument:
    fmt = (fmt or "").lower().lstrip(".")
    if fmt == "pdf":
        try:
            return _extract_pdf(source)
        except Exception as exc:  # pragma: no cover
            return ExtractedDocument(status="unreadable", errors=[f"Could not read this PDF: {exc}"])
    if fmt in ("docx", "doc"):
        if fmt == "doc":
            return ExtractedDocument(status="unreadable", errors=["Legacy .doc files are not supported. Save the file as PDF or DOCX and upload again."])
        try:
            return _extract_docx(source)
        except Exception as exc:  # pragma: no cover
            return ExtractedDocument(status="unreadable", errors=[f"Could not read this DOCX: {exc}"])
    return ExtractedDocument(status="unreadable", errors=[f"Unsupported file format: {fmt}. Upload a PDF or DOCX file."])


def extract_plain_text(path: str | Path, fmt: str) -> str:
    return extract_document(path, fmt).text
