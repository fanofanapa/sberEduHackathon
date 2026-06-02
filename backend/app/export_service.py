"""
Export service: generates DOCX and PDF files for task variants.

Student mode: variants only (no header, no answers).
Teacher mode: full document with header, source task, analysis, answers, and answer keys.

Font: Times New Roman (Liberation Serif registered under TNR name).
Sizes: 14pt body text, 18pt headings.
Color: black only.

LaTeX math formulas ($...$) are converted to Unicode characters for proper
rendering in both DOCX and PDF output.
"""

import json
import os
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

# ============================================================
# LaTeX → Unicode converter
# ============================================================
from app.latex_to_unicode import convert_latex_to_unicode

# ============================================================
# ReportLab PDF imports
# ============================================================
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm, mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, HRFlowable, KeepTogether
)

# ============================================================
# Font setup: Liberation Serif (metrically compatible with Times New Roman)
# ============================================================

_FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"

# Register Liberation Serif as Times New Roman
_TNR_FILES = {
    "Times New Roman": "times.ttf",
    "Times New Roman,Bold": "times-bold.ttf",
}

for _font_name, _font_file in _TNR_FILES.items():
    _font_path = _FONTS_DIR / _font_file
    if _font_path.exists():
        try:
            pdfmetrics.registerFont(TTFont(_font_name, str(_font_path)))
        except Exception:
            pass

# Also try system DejaVu as fallback for Cyrillic + math symbols
_DEJAVU_DIR = "/usr/share/fonts/truetype/dejavu"
for _fname, _ffile in [
    ("DejaVuSans", "DejaVuSans.ttf"),
    ("DejaVuSans-Bold", "DejaVuSans-Bold.ttf"),
    ("DejaVuSans-Oblique", "DejaVuSans-Oblique.ttf"),
    ("DejaVuSans-BoldOblique", "DejaVuSans-BoldOblique.ttf"),
]:
    try:
        pdfmetrics.registerFont(TTFont(_fname, f"{_DEJAVU_DIR}/{_ffile}"))
    except Exception:
        pass

# ============================================================
# python-docx imports
# ============================================================
import docx
from docx.shared import Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


# ============================================================
# Constants
# ============================================================

DOCX_FONT = "Times New Roman"
BODY_SIZE = 14
HEADING_SIZE = 18
BLACK = RGBColor(0, 0, 0)


# ============================================================
# Shared helpers
# ============================================================


def _format_text(text: str | list[str]) -> str:
    """Convert LaTeX formulas to Unicode for export.
    Handles both string and list of strings (for multi-part answers)."""
    if not text:
        return ""
    if isinstance(text, list):
        return text
    return convert_latex_to_unicode(text)


def _format_answer_for_export(answer: str | list[str]) -> str:
    """Format answer for DOCX/PDF export. Converts list to numbered list."""
    if not answer:
        return "—"
    if isinstance(answer, list):
        if not answer:
            return "—"
        lines = []
        for i, item in enumerate(answer, 1):
            formatted = _format_text(item) if item else "—"
            lines.append(f"{i}. {formatted}")
        return "\n".join(lines)
    return _format_text(answer)


def _get_generation_data(generation: dict) -> dict:
    """Parse generation dict into structured data."""
    result = json.loads(generation["result_json"])
    return {
        "id": generation["id"],
        "subject": generation["subject"],
        "grade_level": generation["grade_level"],
        "source_task": generation["source_task"],
        "created_at": generation["created_at"],
        "with_answers": bool(generation.get("with_answers", True)),
        "variants": result.get("variants", []),
        "analysis": result.get("analysis", ""),
    }


def _format_date(iso_str: str) -> str:
    """Format ISO date to readable Russian date."""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%d.%m.%Y %H:%M")
    except (ValueError, AttributeError):
        return iso_str


# ============================================================
# DOCX helpers
# ============================================================

def _add_run_with_font(paragraph, text, bold=False, italic=False, size=None):
    """Add a run with Times New Roman font."""
    run = paragraph.add_run(text)
    if bold:
        run.bold = True
    if italic:
        run.italic = True
    if size is not None:
        run.font.size = Pt(size)
    run.font.color.rgb = BLACK

    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = docx.oxml.OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), DOCX_FONT)
    rFonts.set(qn('w:hAnsi'), DOCX_FONT)
    rFonts.set(qn('w:cs'), DOCX_FONT)
    rFonts.set(qn('w:eastAsia'), DOCX_FONT)

    return run


def _add_plain_heading(doc, text, size=HEADING_SIZE):
    """Add a heading as a plain paragraph with TNR font."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(6)
    _add_run_with_font(p, text, bold=True, size=size)
    return p


def _apply_font_to_paragraph(paragraph, size=BODY_SIZE):
    """Apply Times New Roman to all runs in a paragraph."""
    for run in paragraph.runs:
        run.font.name = DOCX_FONT
        run.font.size = Pt(size)
        run.font.color.rgb = BLACK
        rPr = run._r.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = docx.oxml.OxmlElement('w:rFonts')
            rPr.insert(0, rFonts)
        rFonts.set(qn('w:ascii'), DOCX_FONT)
        rFonts.set(qn('w:hAnsi'), DOCX_FONT)
        rFonts.set(qn('w:cs'), DOCX_FONT)
        rFonts.set(qn('w:eastAsia'), DOCX_FONT)


# ============================================================
# DOCX Export
# ============================================================

def generate_docx(generation: dict, mode: str = "student") -> BytesIO:
    """
    Generate a DOCX file with task variants.

    Student mode: variants only, no header.
    Teacher mode: full document with header, answers, and keys.
    """
    data = _get_generation_data(generation)
    doc = docx.Document()

    # ---- Default style ----
    style = doc.styles["Normal"]
    style.font.name = DOCX_FONT
    style.font.size = Pt(BODY_SIZE)
    style.font.color.rgb = BLACK
    style.paragraph_format.space_after = Pt(6)
    style.paragraph_format.line_spacing = 1.15

    rPr = style.element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = docx.oxml.OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), DOCX_FONT)
    rFonts.set(qn('w:hAnsi'), DOCX_FONT)
    rFonts.set(qn('w:cs'), DOCX_FONT)
    rFonts.set(qn('w:eastAsia'), DOCX_FONT)

    # Set margins
    for section in doc.sections:
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(1.5)

    # ---- Teacher-only: header ----
    if mode == "teacher":
        _add_docx_header(doc, data)

    # ---- Teacher-only: source task + analysis ----
    if mode == "teacher":
        _add_plain_heading(doc, "Исходное задание")
        p = doc.add_paragraph(_format_text(data["source_task"]))
        _apply_font_to_paragraph(p)

        if data["analysis"]:
            _add_plain_heading(doc, "Анализ задания")
            p = doc.add_paragraph(_format_text(data["analysis"]))
            _apply_font_to_paragraph(p)

    # ---- Variants ----
    _add_plain_heading(doc, "Варианты заданий")

    for variant in data["variants"]:
        v_num = variant.get("number", "?")
        task_text = _format_text(variant.get("task", ""))
        answer_text = _format_answer_for_export(variant.get("answer", ""))

        # Variant heading
        _add_plain_heading(doc, f"Вариант {v_num}", size=HEADING_SIZE)

        # Task text
        p = doc.add_paragraph(task_text)
        _apply_font_to_paragraph(p)
        p.paragraph_format.space_after = Pt(12)

        # Answer (teacher mode only)
        if mode == "teacher" and answer_text:
            p = doc.add_paragraph()
            _add_run_with_font(p, "Ответ: ", bold=True, size=BODY_SIZE)
            _add_run_with_font(p, "\n", italic=True, size=BODY_SIZE)
            # For multi-line answers, preserve line breaks
            answer_lines = answer_text.split("\n")
            for i, line in enumerate(answer_lines):
                _add_run_with_font(p, line, italic=True, size=BODY_SIZE)
                if i < len(answer_lines) - 1:
                    p.add_run().add_break()
            p.paragraph_format.space_after = Pt(16)

        # Separator
        if variant != data["variants"][-1]:
            p = doc.add_paragraph("_" * 50)
            _apply_font_to_paragraph(p)

    # ---- Answer keys (teacher mode only) ----
    if mode == "teacher":
        doc.add_page_break()
        _add_plain_heading(doc, "Ключи для учителя")

        table_data = [["№ варианта", "Ответ"]]
        for variant in data["variants"]:
            v_num = variant.get("number", "?")
            answer = _format_answer_for_export(variant.get("answer", "—") or "—")
            table_data.append([str(v_num), answer if answer else "—"])

        table = doc.add_table(rows=len(table_data), cols=2, style="Table Grid")
        for i, row_data in enumerate(table_data):
            for j, cell_text in enumerate(row_data):
                cell = table.cell(i, j)
                cell.text = cell_text
                for paragraph in cell.paragraphs:
                    _apply_font_to_paragraph(paragraph)
                    if i == 0:
                        for run in paragraph.runs:
                            run.bold = True
                            run.font.size = Pt(BODY_SIZE)
                    else:
                        for run in paragraph.runs:
                            run.font.size = Pt(BODY_SIZE)

    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


def _add_docx_header(doc, data: dict):
    """Add header section (teacher mode only)."""
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_run_with_font(title, "Генератор вариантов заданий", bold=True, size=HEADING_SIZE)
    title.paragraph_format.space_after = Pt(4)

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_run_with_font(meta, f"Для учителя (с ответами)  |  {data['subject']}  |  Класс: {data['grade_level']}", size=BODY_SIZE)
    meta.paragraph_format.space_after = Pt(8)

    date_p = doc.add_paragraph()
    date_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_run_with_font(date_p, f"Сгенерировано: {_format_date(data['created_at'])}", size=10)
    date_p.paragraph_format.space_after = Pt(16)

    # Horizontal line
    p = doc.add_paragraph()
    pPr = p._p.get_or_add_pPr()
    pBdr = docx.oxml.OxmlElement('w:pBdr')
    bottom = docx.oxml.OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '12')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '000000')
    pBdr.append(bottom)
    pPr.append(pBdr)
    p.paragraph_format.space_after = Pt(12)


# ============================================================
# PDF Export (reportlab)
# ============================================================

def _escape_for_pdf(text: str) -> str:
    """
    Escape HTML special characters for reportlab Paragraph,
    then convert LaTeX math to Unicode.
    """
    if not text:
        return ""
    # First convert LaTeX to Unicode
    text = convert_latex_to_unicode(text)
    # Then escape HTML special chars
    return (text
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))


def generate_pdf(generation: dict, mode: str = "student") -> BytesIO:
    """
    Generate a PDF file with task variants using reportlab.

    Student mode: variants only, no header.
    Teacher mode: full document with header, answers, and keys.
    """
    data = _get_generation_data(generation)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        leftMargin=2.5 * cm,
        rightMargin=1.5 * cm,
        title=f"Варианты заданий — {data['subject']}",
    )

    styles = getSampleStyleSheet()

    # Title style (18pt, bold, black)
    title_style = ParagraphStyle(
        "CustomTitle",
        parent=styles["Title"],
        fontName="Times New Roman,Bold",
        fontSize=HEADING_SIZE,
        textColor=colors.black,
        spaceAfter=4 * mm,
        alignment=1,
    )

    # Subtitle style
    subtitle_style = ParagraphStyle(
        "Subtitle",
        parent=styles["Normal"],
        fontName="Times New Roman",
        fontSize=BODY_SIZE,
        textColor=colors.black,
        spaceAfter=8 * mm,
        alignment=1,
    )

    # Heading style (18pt, bold)
    heading_style = ParagraphStyle(
        "HeadingCustom",
        parent=styles["Heading1"],
        fontName="Times New Roman,Bold",
        fontSize=HEADING_SIZE,
        textColor=colors.black,
        spaceBefore=8 * mm,
        spaceAfter=4 * mm,
    )

    # Body style (14pt)
    body_style = ParagraphStyle(
        "BodyCustom",
        parent=styles["Normal"],
        fontName="Times New Roman",
        fontSize=BODY_SIZE,
        textColor=colors.black,
        spaceAfter=6 * mm,
        leading=18,
    )

    # Answer style
    answer_style = ParagraphStyle(
        "AnswerCustom",
        parent=styles["Normal"],
        fontName="Times New Roman",
        fontSize=BODY_SIZE,
        textColor=colors.black,
        spaceAfter=8 * mm,
        leading=16,
    )

    # Table header style
    table_header_style = ParagraphStyle(
        "TableHeader",
        parent=styles["Normal"],
        fontName="Times New Roman,Bold",
        fontSize=BODY_SIZE,
        textColor=colors.black,
    )

    table_cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontName="Times New Roman",
        fontSize=BODY_SIZE,
        textColor=colors.black,
    )

    # Build story
    story = []

    # ---- Teacher-only: header ----
    if mode == "teacher":
        story.append(Paragraph("Генератор вариантов заданий", title_style))
        story.append(Paragraph(
            f"Для учителя (с ответами)  |  {data['subject']}  |  Класс: {data['grade_level']}",
            subtitle_style
        ))
        story.append(Paragraph(
            f"Сгенерировано: {_format_date(data['created_at'])}",
            ParagraphStyle("DateStyle", parent=subtitle_style, fontSize=10)
        ))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.black, spaceAfter=6 * mm))

        # Source task
        story.append(Paragraph("Исходное задание", heading_style))
        story.append(Paragraph(_escape_for_pdf(data["source_task"]), body_style))

        if data["analysis"]:
            story.append(Paragraph("Анализ задания", heading_style))
            story.append(Paragraph(_escape_for_pdf(data["analysis"]), body_style))

    # ---- Variants ----
    story.append(Paragraph("Варианты заданий", heading_style))

    for variant in data["variants"]:
        v_num = variant.get("number", "?")
        task_text = _format_text(variant.get("task", ""))
        answer_text = _format_answer_for_export(variant.get("answer", ""))

        variant_elements = KeepTogether([
            Paragraph(f"Вариант {v_num}", heading_style),
            Paragraph(_escape_for_pdf(task_text), body_style),
        ])
        story.append(variant_elements)

        # Answer (teacher mode only)
        if mode == "teacher" and answer_text:
            if isinstance(variant.get("answer"), list) and len(variant.get("answer", [])) > 1:
                # Multi-part answer: render as numbered list
                story.append(Paragraph("<b>Ответы:</b>", answer_style))
                for i, item in enumerate(variant.get("answer", []), 1):
                    formatted = _format_text(item) if item else "—"
                    story.append(
                        Paragraph(f"{i}. {_escape_for_pdf(formatted)}", answer_style)
                    )
            else:
                story.append(
                    Paragraph(f"<b>Ответ:</b> {_escape_for_pdf(answer_text)}", answer_style)
                )

        # Separator
        if variant != data["variants"][-1]:
            story.append(HRFlowable(
                width="80%", thickness=0.5, color=colors.lightgrey,
                spaceAfter=4 * mm, spaceBefore=2 * mm
            ))

    # ---- Answer keys (teacher mode) ----
    if mode == "teacher":
        story.append(PageBreak())
        story.append(Paragraph("Ключи для учителя", heading_style))

        table_data = [
            [
                Paragraph("№ варианта", table_header_style),
                Paragraph("Ответ", table_header_style),
            ]
        ]
        for variant in data["variants"]:
            v_num = variant.get("number", "?")
            answer = _format_answer_for_export(variant.get("answer", "—") or "—")
            table_data.append([
                Paragraph(str(v_num), table_cell_style),
                Paragraph(_escape_for_pdf(answer)) if answer else Paragraph("—", table_cell_style),
            ])

        col_widths = [2 * cm, A4[0] - 5 * cm]
        table = Table(table_data, colWidths=col_widths)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e0e0e0")),
            ("TEXTCOLOR", (0, 0), (-1, -1), colors.black),
            ("FONTNAME", (0, 0), (-1, -1), "Times New Roman"),
            ("FONTSIZE", (0, 0), (-1, -1), BODY_SIZE),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(table)

    doc.build(story)
    buf.seek(0)
    return buf
