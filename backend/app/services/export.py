from __future__ import annotations

import io
import re
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy.orm import Session

from ..config import settings
from ..models import AuditEvent, ExportRecord, GeneratedResume, User, new_id
from .content import content_text, iter_sections, template_info, visible_contact
from .textutil import norm_ws, tokens

PAGE_LIMIT = 2
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class ExportError(Exception):
    pass


# ---------------------------------------------------------------------------
# Shared content -> layout blocks
# ---------------------------------------------------------------------------


def _effective_template(template: str | None, options: dict | None) -> tuple[dict, dict]:
    opts = dict(options or {})
    t = template_info(template or "classic")
    if opts.get("simple_layout"):
        simple = template_info("ats_simple")
        simple["id"] = t["id"]
        simple["name"] = t["name"]
        t = simple
    try:
        scale = float(opts.get("font_scale") or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    scale = max(0.85, min(1.15, scale))
    t = dict(t)
    t["body_size"] = round(float(t["body_size"]) * scale, 2)
    t["name_size"] = round(float(t["name_size"]) * scale, 2)
    t["heading_size"] = round(float(t["heading_size"]) * scale, 2)
    if opts.get("compact"):
        t["body_size"] = round(t["body_size"] * 0.94, 2)
        t["name_size"] = round(t["name_size"] * 0.94, 2)
        t["heading_size"] = round(t["heading_size"] * 0.96, 2)
        t["line_height"] = round(float(t["line_height"]) * 0.95, 3)
        t["margin"] = round(float(t["margin"]) * 0.85, 2)
    return t, opts


def _join_nonempty(parts: list[str], sep: str = " | ") -> str:
    return sep.join(norm_ws(p) for p in parts if norm_ws(p))


def content_blocks(content: dict, template: str | None = None, options: dict | None = None) -> tuple[list[dict], dict, dict]:
    """Turn resume content into a flat list of layout blocks shared by PDF and DOCX renderers."""
    t, opts = _effective_template(template or content.get("template"), options)
    blocks: list[dict] = []
    c = visible_contact(content)
    if norm_ws(c.get("name", "")):
        blocks.append({"type": "name", "text": norm_ws(c["name"])})
    contact_line = _join_nonempty([c.get("email", ""), c.get("phone", ""), c.get("location", "")])
    if contact_line:
        blocks.append({"type": "contact", "text": contact_line})
    if c.get("links"):
        links_line = "  |  ".join(f"{l.get('label', 'Link')}: {norm_ws(l.get('url', ''))}" for l in c["links"] if norm_ws(l.get("url", "")))
        if links_line:
            blocks.append({"type": "links", "text": links_line})

    for section in iter_sections(content):
        if section.get("hidden"):
            continue
        st = section.get("type")
        heading = norm_ws(section.get("heading", "")) or (st or "section").replace("_", " ").title()
        emitted_heading = False

        def ensure_heading():
            nonlocal emitted_heading
            if not emitted_heading:
                blocks.append({"type": "heading", "text": heading})
                emitted_heading = True

        if st == "summary":
            text = norm_ws(section.get("text", ""))
            if text:
                ensure_heading()
                blocks.append({"type": "para", "text": text})
        elif st == "skills":
            items: list[str] = []
            for it in section.get("items") or []:
                if isinstance(it, str) and norm_ws(it):
                    items.append(norm_ws(it))
            for g in section.get("groups") or []:
                label = norm_ws(g.get("label", ""))
                gitems = [norm_ws(i) for i in (g.get("items") or []) if isinstance(i, str) and norm_ws(i)]
                if gitems:
                    items.append((label + ": " if label else "") + ", ".join(gitems))
            if items:
                ensure_heading()
                blocks.append({"type": "para", "text": ", ".join(items)})
        elif st in ("experience", "projects", "education", "certifications", "achievements", "additional"):
            for entry in section.get("entries") or []:
                if not isinstance(entry, dict) or entry.get("hidden"):
                    continue
                if st == "experience":
                    left = _join_nonempty([entry.get("title", ""), entry.get("company", ""), entry.get("employment_type", ""), entry.get("location", "")])
                    dates = norm_ws(entry.get("dates", ""))
                    if not left and not dates:
                        continue
                    ensure_heading()
                    blocks.append({"type": "entry", "bold": left, "rest": (f" — {dates}" if dates else "")})
                    for b in entry.get("bullets") or []:
                        bt = norm_ws(b.get("text", "")) if isinstance(b, dict) else ""
                        if bt:
                            blocks.append({"type": "bullet", "text": bt})
                    tools = [norm_ws(x) for x in (entry.get("tools") or []) if norm_ws(str(x))]
                    if tools:
                        blocks.append({"type": "meta", "text": "Tools: " + ", ".join(tools)})
                elif st == "projects":
                    left = _join_nonempty([entry.get("name", ""), entry.get("organization", "") or entry.get("context", "")])
                    dates = norm_ws(entry.get("dates", ""))
                    if not left and not dates:
                        continue
                    ensure_heading()
                    blocks.append({"type": "entry", "bold": left, "rest": (f" — {dates}" if dates else "")})
                    for b in entry.get("bullets") or []:
                        bt = norm_ws(b.get("text", "")) if isinstance(b, dict) else ""
                        if bt:
                            blocks.append({"type": "bullet", "text": bt})
                    tools = [norm_ws(x) for x in (entry.get("tools") or []) if norm_ws(str(x))]
                    if tools:
                        blocks.append({"type": "meta", "text": "Tools: " + ", ".join(tools)})
                    if norm_ws(entry.get("link", "")):
                        blocks.append({"type": "meta", "text": "Link: " + norm_ws(entry["link"])})
                elif st == "education":
                    left = _join_nonempty([entry.get("degree", ""), entry.get("institution", "")])
                    meta = _join_nonempty([entry.get("dates", ""), entry.get("grade", "")])
                    if not left and not meta:
                        continue
                    ensure_heading()
                    blocks.append({"type": "entry", "bold": left, "rest": (f" — {meta}" if meta else "")})
                    for d in entry.get("details") or []:
                        dt = norm_ws(d) if isinstance(d, str) else ""
                        if dt:
                            blocks.append({"type": "bullet", "text": dt})
                elif st == "certifications":
                    left = norm_ws(entry.get("name", ""))
                    dates = norm_ws(entry.get("dates", ""))
                    rest = _join_nonempty([entry.get("issuer", ""), dates], sep=" — ") if dates else norm_ws(entry.get("issuer", ""))
                    if not left and not rest:
                        continue
                    ensure_heading()
                    blocks.append({"type": "entry", "bold": left, "rest": (f" — {rest}" if rest else "")})
                elif st == "achievements":
                    text = norm_ws(entry.get("text", ""))
                    if text:
                        ensure_heading()
                        blocks.append({"type": "bullet", "text": text})
                elif st == "additional":
                    text = norm_ws(entry.get("text", ""))
                    if text:
                        ensure_heading()
                        blocks.append({"type": "para", "text": text})
    return blocks, t, opts


# ---------------------------------------------------------------------------
# PDF rendering (ReportLab)
# ---------------------------------------------------------------------------


def _hex(color: str, default: str = "#111111"):
    from reportlab.lib.colors import HexColor

    try:
        return HexColor(color)
    except Exception:
        return HexColor(default)


def render_pdf(content: dict, template: str | None = None, options: dict | None = None) -> bytes:
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

    blocks, t, opts = content_blocks(content, template, options)
    buf = io.BytesIO()
    margin = float(t.get("margin", 44.0))
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin * 0.85,
        bottomMargin=margin * 0.85,
        title="Resume",
        author=(content.get("contact") or {}).get("name", "") or "",
        subject="Resume",
        creator="AI Resume Builder",
    )
    accent = _hex(t.get("accent", "#111111"))
    from reportlab.lib.colors import black, white

    align = TA_CENTER if t.get("header_align") == "center" else TA_LEFT
    body_size = float(t.get("body_size", 10.0))
    leading = body_size * float(t.get("line_height", 1.3))
    body = ParagraphStyle(
        "body", fontName=t.get("font", "Helvetica"), fontSize=body_size, leading=leading, textColor=black,
        spaceAfter=1.5, alignment=TA_LEFT,
    )
    bullet = ParagraphStyle(
        "bullet", parent=body, leftIndent=12, firstLineIndent=-9, spaceAfter=1.2, bulletIndent=0,
    )
    meta = ParagraphStyle("meta", parent=body, fontSize=max(7.5, body_size - 1.0), textColor=_hex("#444444"), spaceAfter=1.0)
    entry_st = ParagraphStyle(
        "entry", fontName=t.get("font", "Helvetica"), fontSize=body_size + 0.3, leading=leading + 0.5, textColor=black,
        spaceBefore=4.5, spaceAfter=1.5,
    )
    heading_color = black if opts.get("simple_layout") else accent
    heading = ParagraphStyle(
        "heading", fontName=t.get("heading_font", "Helvetica-Bold"), fontSize=float(t.get("heading_size", 11.0)),
        leading=float(t.get("heading_size", 11.0)) * 1.2, textColor=heading_color, spaceBefore=9, spaceAfter=2.5,
    )
    name_style = ParagraphStyle(
        "name", fontName=t.get("heading_font", "Helvetica-Bold"), fontSize=float(t.get("name_size", 22.0)),
        leading=float(t.get("name_size", 22.0)) * 1.15, textColor=(white if t.get("header_band") and not opts.get("simple_layout") else heading_color),
        alignment=align, spaceAfter=2,
    )
    contact_style = ParagraphStyle(
        "contact", fontName=t.get("font", "Helvetica"), fontSize=max(8.0, body_size - 1.2), leading=max(8.0, body_size - 1.0) * 1.3,
        textColor=(white if t.get("header_band") and not opts.get("simple_layout") else _hex("#222222")), alignment=align,
    )
    links_style = ParagraphStyle("links", parent=contact_style, spaceAfter=4)

    story: list = []
    bullet_char = "-" if opts.get("simple_layout") else t.get("bullet", "•")
    heading_text_case = "upper" if (t.get("heading_case") == "upper" or opts.get("simple_layout")) else "title"

    for b in blocks:
        typ = b["type"]
        if typ == "name":
            txt = xml_escape(b["text"].upper() if t.get("header_align") == "center" and False else b["text"])
            if t.get("header_band") and not opts.get("simple_layout"):
                band = ParagraphStyle("band", parent=name_style, backColor=accent, borderPadding=6)
                story.append(Paragraph(txt, band))
            else:
                story.append(Paragraph(txt, name_style))
        elif typ == "contact":
            style = contact_style
            if t.get("header_band") and not opts.get("simple_layout"):
                style = ParagraphStyle("bandc", parent=contact_style, backColor=accent, borderPadding=6)
            story.append(Paragraph(xml_escape(b["text"]), style))
        elif typ == "links":
            story.append(Paragraph(xml_escape(b["text"]), links_style))
        elif typ == "heading":
            text = b["text"].upper() if heading_text_case == "upper" else b["text"]
            story.append(Paragraph(xml_escape(text), heading))
            if t.get("heading_rule") and not opts.get("simple_layout"):
                story.append(HRFlowable(width="100%", thickness=0.7, color=accent, spaceBefore=1, spaceAfter=4))
        elif typ == "entry":
            bold = xml_escape(b.get("bold", ""))
            rest = xml_escape(b.get("rest", ""))
            story.append(Paragraph(f"<b>{bold}</b>{rest}", entry_st))
        elif typ == "bullet":
            story.append(Paragraph(xml_escape(b["text"]), bullet, bulletText=bullet_char))
        elif typ == "meta":
            story.append(Paragraph(xml_escape(b["text"]), meta))
        elif typ == "para":
            story.append(Paragraph(xml_escape(b["text"]), body))
    if not story:
        story.append(Paragraph("Resume", name_style))
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# DOCX rendering (python-docx)
# ---------------------------------------------------------------------------


def _docx_color(hex_color: str, default: str = "111111"):
    from docx.shared import RGBColor

    h = (hex_color or default).lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = default
    return RGBColor.from_string(h.upper())


def _set_run_font(run, name: str, size_pt: float | None = None, bold: bool | None = None, color=None, italic: bool | None = None) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run.font.name = name
    try:
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(rfonts)
        rfonts.set(qn("w:ascii"), name)
        rfonts.set(qn("w:hAnsi"), name)
        rfonts.set(qn("w:eastAsia"), name)
        rfonts.set(qn("w:cs"), name)
    except Exception:
        pass
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def _add_bottom_border(paragraph, color_hex: str, size: int = 6) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    ppr = paragraph._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), (color_hex or "111111").lstrip("#").upper())
    pbdr.append(bottom)
    ppr.append(pbdr)


def _map_docx_font(font: str, serif: bool | None = None) -> str:
    if font in ("Times-Roman", "Times-Bold", "Times-Italic"):
        return "Times New Roman"
    if serif:
        return "Times New Roman"
    return "Arial"


def render_docx(content: dict, template: str | None = None, options: dict | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt

    blocks, t, opts = content_blocks(content, template, options)
    simple = bool(opts.get("simple_layout"))
    doc = Document()
    margin = float(t.get("margin", 44.0))
    for section in doc.sections:
        section.top_margin = Inches(margin * 0.85 / 72)
        section.bottom_margin = Inches(margin * 0.85 / 72)
        section.left_margin = Inches(margin / 72)
        section.right_margin = Inches(margin / 72)
    normal = doc.styles["Normal"]
    font_name = _map_docx_font(t.get("font", "Helvetica"), t.get("serif"))
    heading_font = _map_docx_font(t.get("heading_font", "Helvetica-Bold"), t.get("serif"))
    normal.font.name = font_name
    normal.font.size = Pt(float(t.get("body_size", 10.0)))
    accent = _docx_color("#111111" if simple else t.get("accent", "#111111"))
    body_size = float(t.get("body_size", 10.0))
    bullet_char = "-" if simple else t.get("bullet", "•")
    heading_upper = t.get("heading_case") == "upper" or simple
    align = WD_ALIGN_PARAGRAPH.CENTER if t.get("header_align") == "center" else WD_ALIGN_PARAGRAPH.LEFT
    from docx.shared import RGBColor

    black = RGBColor(0, 0, 0)
    dark = RGBColor(0x33, 0x33, 0x33)

    for b in blocks:
        typ = b["type"]
        if typ == "name":
            p = doc.add_paragraph()
            p.alignment = align
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(b["text"])
            _set_run_font(run, heading_font, float(t.get("name_size", 22.0)), bold=True, color=accent)
        elif typ in ("contact", "links"):
            p = doc.add_paragraph()
            p.alignment = align
            p.paragraph_format.space_after = Pt(1)
            run = p.add_run(b["text"])
            _set_run_font(run, font_name, max(8.0, body_size - 1.2), color=dark)
        elif typ == "heading":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(9)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
            run = p.add_run(b["text"].upper() if heading_upper else b["text"])
            _set_run_font(run, heading_font, float(t.get("heading_size", 11.0)), bold=True, color=accent)
            if t.get("heading_rule") and not simple:
                _add_bottom_border(p, t.get("accent", "#111111"))
        elif typ == "entry":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4.5)
            p.paragraph_format.space_after = Pt(1.5)
            p.paragraph_format.keep_with_next = True
            r1 = p.add_run(b.get("bold", ""))
            _set_run_font(r1, heading_font, body_size + 0.3, bold=True, color=black)
            if b.get("rest"):
                r2 = p.add_run(b["rest"])
                _set_run_font(r2, font_name, body_size + 0.3, bold=False, color=black)
        elif typ == "bullet":
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.2)
            p.paragraph_format.first_line_indent = Inches(-0.14)
            p.paragraph_format.space_after = Pt(1.2)
            run = p.add_run(f"{bullet_char} {b['text']}")
            _set_run_font(run, font_name, body_size, color=black)
        elif typ == "meta":
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Inches(0.06)
            p.paragraph_format.space_after = Pt(1)
            run = p.add_run(b["text"])
            _set_run_font(run, font_name, max(7.5, body_size - 1.0), color=dark)
        elif typ == "para":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            run = p.add_run(b["text"])
            _set_run_font(run, font_name, body_size, color=black)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Plain text & layout analysis
# ---------------------------------------------------------------------------


def plain_text(content: dict) -> str:
    blocks, _, _ = content_blocks(content)
    lines: list[str] = []
    for b in blocks:
        if b["type"] == "heading":
            lines.append("")
            lines.append(b["text"].upper())
        elif b["type"] == "entry":
            lines.append(f"{b.get('bold', '')}{b.get('rest', '')}")
        elif b["type"] == "bullet":
            lines.append(f"- {b['text']}")
        else:
            lines.append(b["text"])
    return "\n".join(lines).strip() + "\n"


def _page_count_pdf(pdf_bytes: bytes) -> int:
    try:
        import fitz

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        n = doc.page_count
        doc.close()
        return n
    except Exception:
        pass
    try:
        from pypdf import PdfReader

        return len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:
        return 1


def analyze_layout(content: dict, template: str | None = None, options: dict | None = None) -> dict:
    """Estimate the rendered page count for a template/options combination on the same content."""
    pdf_bytes = render_pdf(content, template, options)
    pages = _page_count_pdf(pdf_bytes)
    return {
        "pages": pages,
        "page_limit": PAGE_LIMIT,
        "overflow": pages > PAGE_LIMIT,
        "warning": f"This template makes the resume {pages} pages long. You can keep it, compact the layout, or revert to the previous template." if pages > PAGE_LIMIT else None,
    }


# ---------------------------------------------------------------------------
# ATS check on the exported file
# ---------------------------------------------------------------------------


def _words(text: str) -> list[str]:
    return [w for w in tokens(text) if len(w) > 1]


def check_ats_pdf(pdf_bytes: bytes, content: dict, template: str | None, options: dict | None = None) -> dict:
    from .parsing import extract_document

    checks: list[dict] = []
    blocks, t, opts = content_blocks(content, template, options)
    doc = extract_document(pdf_bytes, "pdf")
    extracted = doc.text or ""
    lower = extracted.lower()

    def add(cid, label, status, detail):
        checks.append({"id": cid, "label": label, "status": status, "detail": detail})

    # 1. Selectable text
    plain = plain_text(content)
    plain_words = _words(plain)
    ext_words = set(_words(extracted))
    found = sum(1 for w in plain_words if w.lower() in ext_words)
    ratio = (found / len(plain_words)) if plain_words else 0.0
    if doc.status == "unreadable" or not extracted.strip():
        add("selectable_text", "Text is selectable and extractable", "fail", "No selectable text could be read from this PDF. Do not use image-based exports.")
    elif ratio >= 0.8:
        add("selectable_text", "Text is selectable and extractable", "pass", f"{int(ratio * 100)}% of the resume text was read back from the PDF.")
    else:
        add("selectable_text", "Text is selectable and extractable", "warn", f"Only {int(ratio * 100)}% of the resume text could be read back from the PDF.")

    # 2. Standard headings
    visible_headings = [b["text"] for b in blocks if b["type"] == "heading"]
    missing_headings = [h for h in visible_headings if h.lower() not in lower]
    if not missing_headings:
        add("headings", "Section headings are readable and standard", "pass", "All section headings were found in the exported file.")
    else:
        add("headings", "Section headings are readable and standard", "warn", "Could not read back: " + ", ".join(missing_headings[:4]) + ".")

    # 3. Contact info
    contact_missing = []
    for key in ("name", "email", "phone"):
        val = norm_ws(visible_contact(content).get(key, ""))
        if val and val.lower() not in lower and re.sub(r"\s+", "", val).lower() not in re.sub(r"\s+", "", lower):
            contact_missing.append(key)
    if not contact_missing:
        add("contact", "Contact details are readable", "pass", "Name and visible contact details were found in the file.")
    else:
        add("contact", "Contact details are readable", "warn", "Could not read back: " + ", ".join(contact_missing) + ".")

    # 4. Images
    images = 0
    drawings = 0
    try:
        import fitz

        d = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page in d:
            images += len(page.get_images(full=True))
        d.close()
    except Exception:
        pass
    if images == 0:
        add("images", "No images or graphics replacing text", "pass", "The PDF contains no embedded images; all content is text.")
    else:
        add("images", "No images or graphics replacing text", "warn", f"The PDF contains {images} image(s); make sure no contact details or headings exist only inside images.")

    # 5. Single column / no tables
    add("single_column", "Single-column layout", "pass", "This export uses a single-column text flow with no tables or text boxes.")

    # 6. Standard fonts
    fonts: set[str] = set()
    try:
        import fitz

        d = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page in d:
            for f in page.get_fonts(full=True):
                if len(f) > 3 and f[3]:
                    fonts.add(str(f[3]).split("+")[-1])
        d.close()
    except Exception:
        pass
    allowed = ("helvetica", "arial", "times", "liberationsans", "liberationserif", "dejavusans", "dejavuserif", "noto")
    odd = [f for f in fonts if not any(a in f.lower() for a in allowed)]
    if not odd:
        add("fonts", "Uses standard fonts", "pass", "Only standard sans-serif/serif fonts are embedded.")
    else:
        add("fonts", "Uses standard fonts", "warn", "Unusual fonts detected: " + ", ".join(sorted(odd)[:3]) + ".")

    # 7. Page count
    pages = _page_count_pdf(pdf_bytes)
    if pages <= PAGE_LIMIT:
        add("page_count", "Page count is reasonable", "pass", f"{pages} page(s).")
    else:
        add("page_count", "Page count is reasonable", "warn", f"{pages} pages — some ATS and recruiters prefer one or two pages.")

    # 8. Bullet characters readable
    has_bullets = any(b["type"] == "bullet" for b in blocks)
    if has_bullets:
        read_bullets = bool(re.search(r"(^|\n)\s*[-•–*▪◦]", extracted))
        add("bullets", "Bullet points survive extraction", "pass" if read_bullets else "warn", "Bullet markers were preserved in the extracted text." if read_bullets else "Bullet markers were not clearly preserved; text is still readable line by line.")
    return _finish_ats(checks, "pdf", pages, len(extracted))


def check_ats_docx(docx_bytes: bytes, content: dict, template: str | None, options: dict | None = None) -> dict:
    from docx import Document

    checks: list[dict] = []
    blocks, t, opts = content_blocks(content, template, options)

    def add(cid, label, status, detail):
        checks.append({"id": cid, "label": label, "status": status, "detail": detail})

    try:
        document = Document(io.BytesIO(docx_bytes))
    except Exception as exc:
        add("selectable_text", "Text is selectable and extractable", "fail", f"The DOCX file could not be opened to verify its text: {exc}")
        return _finish_ats(checks, "docx", 1, 0)
    para_texts = [p.text for p in document.paragraphs if p.text.strip()]
    table_texts = []
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    table_texts.append(cell.text)
    textbox_texts: list[str] = []
    try:
        from docx.oxml.ns import qn

        for tb in document.element.body.iter(qn("w:txbxContent")):
            t = " ".join(x.text for x in tb.iter(qn("w:t")) if x.text)
            if t.strip():
                textbox_texts.append(t)
    except Exception:
        pass
    body = "\n".join(para_texts)
    extracted = "\n".join(para_texts + table_texts + textbox_texts)
    lower = extracted.lower()

    plain = plain_text(content)
    plain_words = _words(plain)
    ext_words = set(_words(extracted))
    found = sum(1 for w in plain_words if w.lower() in ext_words)
    ratio = (found / len(plain_words)) if plain_words else 0.0
    if not extracted.strip():
        add("selectable_text", "Text is selectable and extractable", "fail", "No text was found in this DOCX file.")
    elif ratio >= 0.8:
        add("selectable_text", "Text is selectable and extractable", "pass", f"{int(ratio * 100)}% of the resume text is stored as real, editable text.")
    else:
        add("selectable_text", "Text is selectable and extractable", "warn", f"Only {int(ratio * 100)}% of the resume text could be read back as text.")

    visible_headings = [b["text"] for b in blocks if b["type"] == "heading"]
    missing_headings = [h for h in visible_headings if h.lower() not in lower]
    if not missing_headings:
        add("headings", "Section headings are readable and standard", "pass", "All section headings were found in the exported file.")
    else:
        add("headings", "Section headings are readable and standard", "warn", "Could not read back: " + ", ".join(missing_headings[:4]) + ".")

    contact_missing = []
    for key in ("name", "email", "phone"):
        val = norm_ws(visible_contact(content).get(key, ""))
        if val and val.lower() not in lower and re.sub(r"\s+", "", val).lower() not in re.sub(r"\s+", "", lower):
            contact_missing.append(key)
    if not contact_missing:
        add("contact", "Contact details are readable", "pass", "Name and visible contact details were found in the file.")
    else:
        add("contact", "Contact details are readable", "warn", "Could not read back: " + ", ".join(contact_missing) + ".")

    images = len(getattr(document, "inline_shapes", []) or [])
    if images == 0:
        add("images", "No images or graphics replacing text", "pass", "The DOCX contains no images; all content is real text.")
    else:
        add("images", "No images or graphics replacing text", "warn", f"The DOCX contains {images} image(s); make sure nothing important exists only inside an image.")

    if not document.tables:
        add("single_column", "Single-column layout", "pass", "No tables are used; text is laid out as a single column.")
    else:
        add("single_column", "Single-column layout", "warn", f"The DOCX contains {len(document.tables)} table(s), which some ATS parsers read out of order.")

    if not textbox_texts:
        add("text_boxes", "No text boxes", "pass", "No floating text boxes are used.")
    else:
        add("text_boxes", "No text boxes", "warn", f"{len(textbox_texts)} text box(es) were found; some ATS parsers skip text boxes.")

    add("fonts", "Uses standard fonts", "pass", "Standard Arial/Times New Roman fonts are used.")
    pages = max(1, len(para_texts) // 42 + 1)
    if pages <= PAGE_LIMIT:
        add("page_count", "Page count is reasonable", "pass", f"About {pages} page(s).")
    else:
        add("page_count", "Page count is reasonable", "warn", f"About {pages} pages — some ATS and recruiters prefer one or two pages.")
    has_bullets = any(b["type"] == "bullet" for b in blocks)
    if has_bullets:
        read_bullets = any(re.match(r"^\s*[-•–*▪◦]\s+", t) for t in para_texts)
        add("bullets", "Bullet points survive extraction", "pass" if read_bullets else "warn", "Bullet characters are stored as text." if read_bullets else "Bullet markers were not clearly preserved; text is still readable line by line.")
    return _finish_ats(checks, "docx", pages, len(extracted))


def _finish_ats(checks: list[dict], fmt: str, pages: int, chars: int) -> dict:
    failed = [c for c in checks if c["status"] == "fail"]
    warned = [c for c in checks if c["status"] == "warn"]
    if failed:
        status = "failed"
        summary = "This file has ATS problems that need attention: " + "; ".join(c["label"] for c in failed) + "."
    elif warned:
        status = "warnings"
        summary = f"No blocking problems found, with {len(warned)} warning(s): " + "; ".join(c["label"] for c in warned) + "."
    else:
        status = "passed"
        summary = "Text is selectable, headings and contact details are readable, and the layout is single-column."
    return {
        "file_format": fmt,
        "status": status,
        "ats_friendly": not failed,
        "summary": summary,
        "checks": checks,
        "pages": pages,
        "extracted_chars": chars,
        "passed": sum(1 for c in checks if c["status"] == "pass"),
        "warnings": len(warned),
        "failed": len(failed),
        "total": len(checks),
    }


def check_ats_bytes(file_bytes: bytes, fmt: str, content: dict, template: str | None, options: dict | None = None) -> dict:
    if fmt == "pdf":
        return check_ats_pdf(file_bytes, content, template, options)
    return check_ats_docx(file_bytes, content, template, options)


# ---------------------------------------------------------------------------
# Export records
# ---------------------------------------------------------------------------


def exports_dir(user_id: int) -> Path:
    p = Path(settings.data_dir) / "exports" / str(user_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _export_filename(user: User, resume: GeneratedResume, fmt: str) -> str:
    name = ""
    if resume.content:
        name = norm_ws(((resume.content.get("contact") or {}).get("name")) or "")
    if not name:
        name = norm_ws(resume.display_name) or norm_ws(user.name) or "Resume"
    # For tailored resumes, prefer the target role in the filename
    role = ""
    if resume.kind == "tailored" and resume.job_title:
        role = norm_ws(resume.job_title)
    base = name + (f" - {role}" if role else "") + " - Resume"
    safe = _UNSAFE_FILENAME_RE.sub("_", base).strip("_")
    safe = re.sub(r"_+", "_", safe)[:120] or "resume"
    return f"{safe}.{fmt}"


def render_resume(content: dict, fmt: str, template: str | None = None, options: dict | None = None) -> bytes:
    fmt = (fmt or "pdf").lower()
    if fmt == "pdf":
        return render_pdf(content, template, options)
    if fmt == "docx":
        return render_docx(content, template, options)
    raise ExportError("Unsupported export format. Choose PDF or DOCX.")


def export_resume(db: Session, user: User, resume: GeneratedResume, fmt: str, template: str | None = None, options: dict | None = None) -> ExportRecord:
    fmt = (fmt or "pdf").lower()
    if fmt not in ("pdf", "docx"):
        raise ExportError("Unsupported export format. Choose PDF or DOCX.")
    tpl = template or resume.template or "classic"
    opts = {**(resume.format_options or {}), **(options or {})}
    record_id = new_id("exp_")
    filename = _export_filename(user, resume, fmt)
    record = ExportRecord(
        id=record_id, user_id=user.id, resume_id=resume.id, resume_revision=int(resume.revision or 0),
        format=fmt, template=tpl, filename=filename, stored_path="", status="ready", ats_check={},
    )
    try:
        data = render_resume(resume.content or {}, fmt, tpl, opts)
        dest = exports_dir(user.id) / f"{record_id}.{fmt}"
        dest.write_bytes(data)
        ats = check_ats_bytes(data, fmt, resume.content or {}, tpl, opts)
        record.stored_path = str(dest)
        record.size_bytes = len(data)
        record.ats_check = ats
        record.status = "ready"
    except Exception as exc:
        record.status = "failed"
        record.error = str(exc)
        record.ats_check = {"status": "failed", "ats_friendly": False, "summary": f"The file could not be created: {exc}", "checks": []}
        db.add(record)
        db.add(AuditEvent(user_id=user.id, action="export.failed", detail={"resume_id": resume.id, "format": fmt, "error": str(exc)[:300]}))
        db.commit()
        raise ExportError(f"The {fmt.upper()} file could not be created. Try again or choose another format. ({exc})")
    db.add(record)
    db.add(AuditEvent(user_id=user.id, action="export.created", detail={"resume_id": resume.id, "format": fmt, "export_id": record.id, "ats_status": record.ats_check.get("status")}))
    db.commit()
    db.refresh(record)
    return record


def export_to_dict(rec: ExportRecord) -> dict:
    return {
        "id": rec.id,
        "resume_id": rec.resume_id,
        "resume_revision": rec.resume_revision,
        "format": rec.format,
        "template": rec.template,
        "filename": rec.filename,
        "size_bytes": rec.size_bytes,
        "status": rec.status,
        "error": rec.error,
        "ats_check": rec.ats_check or {},
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "download_url": f"/api/exports/{rec.id}/download",
    }


def simple_preview(content: dict) -> str:
    """Plain-text version of the content (used for diff previews and quick previews)."""
    return plain_text(content)
