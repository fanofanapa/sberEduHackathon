"""
Export service: generates DOCX and PDF files for task variants.
- Student mode: variants without answers, no source/analysis sections
- Teacher mode: full document with answers, source task, analysis, and answer keys

Fonts:
- PDF: DejaVu Sans (full Unicode: Cyrillic + math symbols ∠, ≤, ≥, π, etc.)
- DOCX: DejaVu Sans (embedded via run-level font properties)
"""

import json
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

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

# Register DejaVu Sans for PDF (covers Cyrillic + full math symbols)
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
        pass  # May already be registered

# ============================================================
# python-docx imports
# ============================================================
import docx
from docx.shared import Pt, RGBColor, Inches, Cm, Emu
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


# ============================================================
# Shared helpers
# ============================================================

# The font name we use everywhere (both DOCX runs and PDF styles)
UNICODE_FONT = "DejaVu Sans"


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
# DOCX helper: create a run with explicit Unicode font
# ============================================================

def _add_run_with_font(paragraph, text, bold=False, italic=False, size=None, color=None):
    """
    Add a run to a paragraph with explicit DejaVu Sans font via rFonts.
    
    python-docx doesn't always set w:cs (complex script) which is needed
    for proper Unicode rendering in DOCX readers. We set it manually.
    """
    run = paragraph.add_run(text)
    
    if bold:
        run.bold = True
    if italic:
        run.italic = True
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    
    # Explicitly set rFonts for ALL run properties to ensure Unicode fallback
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = docx.oxml.OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), UNICODE_FONT)
    rFonts.set(qn('w:hAnsi'), UNICODE_FONT)
    rFonts.set(qn('w:cs'), UNICODE_FONT)
    rFonts.set(qn('w:eastAsia'), UNICODE_FONT)
    
    return run


def _add_heading_with_font(doc, text, level=1):
    """
    Add a heading with explicit DejaVu Sans font on all runs.
    """
    heading = doc.add_heading(text, level=level)
    for run in heading.runs:
        run.font.name = UNICODE_FONT
        # Also set rFonts explicitly
        rPr = run._r.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = docx.oxml.OxmlElement('w:rFonts')
            rPr.insert(0, rFonts)
        rFonts.set(qn('w:ascii'), UNICODE_FONT)
        rFonts.set(qn('w:hAnsi'), UNICODE_FONT)
        rFonts.set(qn('w:cs'), UNICODE_FONT)
        rFonts.set(qn('w:eastAsia'), UNICODE_FONT)
    return heading


# ============================================================
# DOCX Export
# ============================================================

def generate_docx(generation: dict, mode: str = "student") -> BytesIO:
    """
    Generate a DOCX file with task variants.
    
    Args:
        generation: dict from database
        mode: "student" (no answers) or "teacher" (with answers + keys)
    
    Returns:
        BytesIO with the DOCX file
    """
    data = _get_generation_data(generation)
    doc = docx.Document()

    # ---- Default style: use DejaVu Sans ----
    style = doc.styles["Normal"]
    style.font.name = UNICODE_FONT
    style.font.size = Pt(12)
    style.paragraph_format.space_after = Pt(6)
    style.paragraph_format.line_spacing = 1.15
    
    # Set rFonts on the style itself for fallback
    rPr = style.element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = docx.oxml.OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), UNICODE_FONT)
    rFonts.set(qn('w:hAnsi'), UNICODE_FONT)
    rFonts.set(qn('w:cs'), UNICODE_FONT)
    rFonts.set(qn('w:eastAsia'), UNICODE_FONT)

    # Set margins
    for section in doc.sections:
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(1.5)

    # ---- Title page / Header ----
    _add_docx_header(doc, data, mode)

    # ---- Teacher-only sections ----
    if mode == "teacher":
        # Source task
        _add_heading_with_font(doc, "Исходное задание", level=2)
        p = doc.add_paragraph(data["source_task"])
        _apply_unicode_font_to_paragraph(p)
        
        # Analysis (if present)
        if data["analysis"]:
            _add_heading_with_font(doc, "Анализ задания", level=2)
            p = doc.add_paragraph(data["analysis"])
            _apply_unicode_font_to_paragraph(p)

    # ---- Variants ----
    _add_heading_with_font(doc, "Варианты заданий", level=2)

    for variant in data["variants"]:
        v_num = variant.get("number", "?")
        task_text = variant.get("task", "")
        answer_text = variant.get("answer", "")

        # Variant heading
        _add_heading_with_font(doc, f"Вариант {v_num}", level=3)
        for run in doc.paragraphs[-1].runs:
            run.font.size = Pt(14)

        # Task text
        p = doc.add_paragraph(task_text)
        _apply_unicode_font_to_paragraph(p)
        p.paragraph_format.space_after = Pt(12)

        # Answer (teacher mode only)
        if mode == "teacher" and answer_text:
            p = doc.add_paragraph()
            _add_run_with_font(p, "Ответ: ", bold=True, size=11, color=RGBColor(0, 100, 0))
            _add_run_with_font(p, answer_text, italic=True, size=11, color=RGBColor(0, 100, 0))
            p.paragraph_format.space_after = Pt(16)

        # Separator
        if variant != data["variants"][-1]:
            p = doc.add_paragraph("_" * 50)
            _apply_unicode_font_to_paragraph(p)

    # ---- Answer keys (teacher mode only) ----
    if mode == "teacher":
        doc.add_page_break()
        _add_heading_with_font(doc, "Ключи для учителя", level=2)

        # Table of answers
        table_data = [["№ варианта", "Ответ"]]
        for variant in data["variants"]:
            v_num = variant.get("number", "?")
            answer = variant.get("answer", "—")
            table_data.append([str(v_num), answer if answer else "—"])

        table = doc.add_table(rows=len(table_data), cols=2, style="Table Grid")
        for i, row_data in enumerate(table_data):
            for j, cell_text in enumerate(row_data):
                cell = table.cell(i, j)
                cell.text = cell_text
                for paragraph in cell.paragraphs:
                    _apply_unicode_font_to_paragraph(paragraph)
                    if i == 0:  # Header row
                        for run in paragraph.runs:
                            run.bold = True
                            run.font.size = Pt(11)
                    else:
                        for run in paragraph.runs:
                            run.font.size = Pt(11)

    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


def _apply_unicode_font_to_paragraph(paragraph):
    """Apply DejaVu Sans font to all runs in a paragraph."""
    for run in paragraph.runs:
        run.font.name = UNICODE_FONT
        rPr = run._r.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = docx.oxml.OxmlElement('w:rFonts')
            rPr.insert(0, rFonts)
        rFonts.set(qn('w:ascii'), UNICODE_FONT)
        rFonts.set(qn('w:hAnsi'), UNICODE_FONT)
        rFonts.set(qn('w:cs'), UNICODE_FONT)
        rFonts.set(qn('w:eastAsia'), UNICODE_FONT)


def _add_docx_header(doc, data: dict, mode: str):
    """Add header/title section to the DOCX document."""
    # Title
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_run_with_font(title, "Генератор вариантов заданий", bold=True, size=18,
                       color=RGBColor(0, 51, 102))
    title.paragraph_format.space_after = Pt(4)

    # Meta info
    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    mode_label = "Для учителя (с ответами)" if mode == "teacher" else "Для учеников"
    _add_run_with_font(meta, f"{mode_label}  |  {data['subject']}  |  Класс: {data['grade_level']}",
                       size=11, color=RGBColor(100, 100, 100))
    meta.paragraph_format.space_after = Pt(8)

    # Date
    date_p = doc.add_paragraph()
    date_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_run_with_font(date_p, f"Сгенерировано: {_format_date(data['created_at'])}",
                       size=10, color=RGBColor(140, 140, 140))
    date_p.paragraph_format.space_after = Pt(16)

    # Horizontal line
    p = doc.add_paragraph()
    pPr = p._p.get_or_add_pPr()
    pBdr = docx.oxml.OxmlElement('w:pBdr')
    bottom = docx.oxml.OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '12')
    bottom.set(qn('w:space'), '1')
    bottom.set(qn('w:color'), '003366')
    pBdr.append(bottom)
    pPr.append(pBdr)
    p.paragraph_format.space_after = Pt(12)


# ============================================================
# PDF Export (reportlab)
# ============================================================

def generate_pdf(generation: dict, mode: str = "student") -> BytesIO:
    """
    Generate a PDF file with task variants using reportlab.
    
    Args:
        generation: dict from database
        mode: "student" (no answers) or "teacher" (with answers + keys)
    
    Returns:
        BytesIO with the PDF file
    """
    data = _get_generation_data(generation)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=2*cm,
        bottomMargin=2*cm,
        leftMargin=2.5*cm,
        rightMargin=1.5*cm,
        title=f"Варианты заданий — {data['subject']}",
    )

    styles = getSampleStyleSheet()

    # Custom styles with DejaVu Sans Unicode font
    title_style = ParagraphStyle(
        "CustomTitle",
        parent=styles["Title"],
        fontName="DejaVuSans-Bold",
        fontSize=18,
        textColor=colors.HexColor("#003366"),
        spaceAfter=4*mm,
        alignment=1,  # center
    )

    subtitle_style = ParagraphStyle(
        "Subtitle",
        parent=styles["Normal"],
        fontName="DejaVuSans",
        fontSize=11,
        textColor=colors.HexColor("#646464"),
        spaceAfter=8*mm,
        alignment=1,
    )

    heading1_style = ParagraphStyle(
        "Heading1Custom",
        parent=styles["Heading1"],
        fontName="DejaVuSans-Bold",
        fontSize=16,
        textColor=colors.HexColor("#003366"),
        spaceBefore=8*mm,
        spaceAfter=4*mm,
    )

    heading2_style = ParagraphStyle(
        "Heading2Custom",
        parent=styles["Heading2"],
        fontName="DejaVuSans-Bold",
        fontSize=14,
        textColor=colors.HexColor("#005580"),
        spaceBefore=6*mm,
        spaceAfter=3*mm,
    )

    body_style = ParagraphStyle(
        "BodyCustom",
        parent=styles["Normal"],
        fontName="DejaVuSans",
        fontSize=12,
        spaceAfter=6*mm,
        leading=18,
    )

    answer_style = ParagraphStyle(
        "AnswerCustom",
        parent=styles["Normal"],
        fontName="DejaVuSans",
        fontSize=11,
        textColor=colors.HexColor("#006400"),
        spaceAfter=8*mm,
        leading=16,
    )

    # Build story
    story = []

    # Title
    story.append(Paragraph("Генератор вариантов заданий", title_style))
    mode_label = "Для учителя (с ответами)" if mode == "teacher" else "Для учеников"
    story.append(Paragraph(
        f"{mode_label}  |  {data['subject']}  |  Класс: {data['grade_level']}",
        subtitle_style
    ))
    story.append(Paragraph(
        f"Сгенерировано: {_format_date(data['created_at'])}",
        ParagraphStyle("DateStyle", parent=subtitle_style, fontSize=10, textColor=colors.grey)
    ))

    # Horizontal rule
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#003366"), spaceAfter=6*mm))

    # Source task and analysis — teacher mode only
    if mode == "teacher":
        story.append(Paragraph("Исходное задание", heading1_style))
        story.append(Paragraph(_escape_html(data["source_task"]), body_style))

        if data["analysis"]:
            story.append(Paragraph("Анализ задания", heading1_style))
            story.append(Paragraph(_escape_html(data["analysis"]), body_style))

    # Variants
    story.append(Paragraph("Варианты заданий", heading1_style))

    for variant in data["variants"]:
        v_num = variant.get("number", "?")
        task_text = variant.get("task", "")
        answer_text = variant.get("answer", "")

        # Keep variant content together if possible
        variant_elements = KeepTogether([
            Paragraph(f"Вариант {v_num}", heading2_style),
            Paragraph(_escape_html(task_text), body_style),
        ])
        story.append(variant_elements)

        # Answer (teacher mode only)
        if mode == "teacher" and answer_text:
            story.append(
                Paragraph(f"<b>Ответ:</b> {_escape_html(answer_text)}", answer_style)
            )

        # Separator between variants
        if variant != data["variants"][-1]:
            story.append(HRFlowable(width="80%", thickness=0.5, color=colors.lightgrey, spaceAfter=4*mm, spaceBefore=2*mm))

    # Answer keys (teacher mode)
    if mode == "teacher":
        story.append(PageBreak())
        story.append(Paragraph("Ключи для учителя", heading1_style))

        # Table
        table_data = [["№ варианта", "Ответ"]]
        for variant in data["variants"]:
            v_num = variant.get("number", "?")
            answer = variant.get("answer", "—")
            table_data.append([str(v_num), _escape_html(answer if answer else "—")])

        col_widths = [2*cm, A4[0] - 5*cm]
        table = Table(table_data, colWidths=col_widths)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#003366")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
            ("FONTNAME", (0, 0), (-1, 0), "DejaVuSans-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 11),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f0f4f8")),
            ("FONTNAME", (0, 1), (-1, -1), "DejaVuSans"),
            ("FONTSIZE", (0, 1), (-1, -1), 11),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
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


def _escape_html(text: str) -> str:
    """Escape HTML special characters for reportlab Paragraph."""
    if not text:
        return ""
    return (text
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))
