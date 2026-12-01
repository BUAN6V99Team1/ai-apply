"""Render exact draft versions to PDF and measure them.

``ReportLabRenderer`` lays a draft out in one fixed, readable format: US Letter,
0.75-inch margins, 10.5 pt Helvetica body text, and bold headings. Headings stay with the text that follows them. It never
changes the font, spacing, or margins to make a document fit, and it never
truncates text. Length is controlled only by draft *content*, which the model
chooses.

Page counts are measured independently with ``pypdf`` from the produced PDF
bytes, not taken from the layout engine. This is the same counter the
mini-project used (``document.py::count_pdf_pages``).

The renderer adds the contact header (name, phone, email, location) from the
profile's ``contact`` fields at render time. Drafts and model inputs never
contain those fields, and ``scrub`` removes them from any page text shown back
to the model.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any, Protocol
from xml.sax.saxutils import escape

PAGE_LIMITS = {"resume": (1, 2), "cover_letter": (1, 1)}

BODY_PT = 10.5
LEADING_PT = 13.5
MARGIN_IN = 0.75


class RenderError(RuntimeError):
    pass


@dataclass
class RenderOutput:
    pdf_bytes: bytes
    pages: int
    page_texts: list[str]


class Renderer(Protocol):
    name: str

    def render(self, document: str, draft: dict[str, Any], context: dict[str, Any]) -> RenderOutput: ...


def page_use(pdf_bytes: bytes, page: int = 0) -> float | None:
    """The share of one page's height between its first and last line of text (0-1), read from the PDF itself
    (INC-021: a one-page résumé left half its page empty while relevant records were unused)."""
    import io
    from pypdf import PdfReader
    try:
        p = PdfReader(io.BytesIO(pdf_bytes)).pages[page]
    except Exception:  # noqa: BLE001 - a measurement only
        return None
    ys: list[float] = []

    def visit(text, cm, tm, font_dict, font_size):
        if text and text.strip():  # the text's position on the page: text matrix applied through the page transform
            ys.append(tm[4] * cm[1] + tm[5] * cm[3] + cm[5])
    p.extract_text(visitor_text=visit)
    if not ys:
        return None
    height = float(p.mediabox.height)
    usable = height - 2 * 54  # the renderer's top and bottom margins are about 0.75 inch
    return max(0.0, min(1.0, (max(ys) - min(ys)) / usable)) if usable > 0 else None


def measure_pdf(pdf_bytes: bytes) -> tuple[int, list[str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    return len(reader.pages), [(page.extract_text() or "") for page in reader.pages]


def scrub(text: str, contact: dict[str, str]) -> str:
    for key in ("Name", "Phone", "Email"):
        value = contact.get(key)
        if value:
            text = text.replace(value, f"[{key.lower()} omitted]")
    return text


class ReportLabRenderer:
    name = "reportlab"

    def render(self, document: str, draft: dict[str, Any], context: dict[str, Any]) -> RenderOutput:
        try:
            from reportlab.lib.enums import TA_CENTER
            from reportlab.lib.pagesizes import LETTER
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.lib.units import inch
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
        except ImportError as exc:  # pragma: no cover - environment problem
            raise RenderError(f"reportlab is not installed: {exc}") from None

        body = ParagraphStyle("body", fontName="Helvetica", fontSize=BODY_PT, leading=LEADING_PT, spaceAfter=2)
        bullet = ParagraphStyle("bullet", parent=body, leftIndent=14, bulletIndent=4, spaceAfter=1)
        name = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=16, leading=20, alignment=TA_CENTER)
        contact_style = ParagraphStyle("contact", parent=body, alignment=TA_CENTER, spaceAfter=8)
        section = ParagraphStyle("section", fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=8, spaceAfter=3,
                                 keepWithNext=1)
        entry = ParagraphStyle("entry", fontName="Helvetica-Bold", fontSize=BODY_PT, leading=LEADING_PT, spaceBefore=4,
                               keepWithNext=1)
        sub = ParagraphStyle("sub", fontName="Helvetica-Oblique", fontSize=BODY_PT, leading=LEADING_PT, keepWithNext=1)

        contact = context["contact"]
        header_bits = [contact.get(k, "") for k in ("Phone", "Email", "Location") if contact.get(k)]
        story: list[Any] = [Paragraph(escape(contact.get("Name", "")), name),
                            Paragraph(escape("  |  ".join(header_bits)), contact_style)]

        if document == "resume":
            story.append(Paragraph("SUMMARY", section))
            story.append(Paragraph(escape(draft["summary"]["text"]), body))
            for sec in draft["sections"]:
                story.append(Paragraph(escape(sec["heading"].upper()), section))
                for ent in sec["entries"]:
                    # an entry headed with its own section's name ("Skills" under SKILLS) would print the name twice
                    if ent.get("heading") and " ".join(ent["heading"].lower().split()) != " ".join(sec["heading"].lower().split()):
                        story.append(Paragraph(escape(ent["heading"]), entry))
                    if ent.get("subheading"):
                        story.append(Paragraph(escape(ent["subheading"]), sub))
                    for b in ent["bullets"]:
                        story.append(Paragraph(escape(b["text"]), bullet, bulletText="•"))
        elif document == "cover_letter":
            posting = context["posting"]
            for line in (context["as_of"], "", f"Hiring Team, {posting['employer']}",
                         f"Re: {posting['title']}", "", "Dear Hiring Team,"):
                story.append(Paragraph(escape(line), body) if line else Spacer(1, 6))
            for p in draft["paragraphs"]:
                story.append(Spacer(1, 4))
                story.append(Paragraph(escape(p["text"]), body))
            story += [Spacer(1, 8), Paragraph("Sincerely,", body), Paragraph(escape(contact.get("Name", "")), body)]
        else:
            raise RenderError(f"unknown document type {document!r}")

        buf = io.BytesIO()
        margin = MARGIN_IN * inch
        doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=margin, rightMargin=margin,
                                topMargin=margin, bottomMargin=margin, title=f"{document} draft",
                                author="AI Apply (unapproved draft)",
                                invariant=1)  # reproducible bytes; no creation time or timezone in metadata
        try:
            doc.build(story)
        except Exception as exc:  # reportlab layout errors
            raise RenderError(f"layout failed: {type(exc).__name__}: {exc}") from None
        pdf = buf.getvalue()
        pages, texts = measure_pdf(pdf)
        return RenderOutput(pdf, pages, texts)
