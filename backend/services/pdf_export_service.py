"""Programmatic ReportLab PDF exporter for saved CompetitorIQ intelligence reports."""

import io
import logging
from pathlib import Path
from typing import List, Optional, Tuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.schemas.stage5f import ReportDetailOut

logger = logging.getLogger(__name__)

_PRIMARY_DARK = colors.HexColor("#172033")
_SECONDARY_SLATE = colors.HexColor("#667085")
_PRIMARY_ACCENT = colors.HexColor("#4F46E5")
_SURFACE_BG = colors.HexColor("#F5F7FA")
_BORDER_COLOR = colors.HexColor("#E6EAF0")
_SUCCESS_COLOR = colors.HexColor("#16A37A")
_WARNING_COLOR = colors.HexColor("#D99525")

_FONT_INIT_DONE = False
_REGULAR_FONT = "Helvetica"
_BOLD_FONT = "Helvetica-Bold"


def _ensure_unicode_fonts() -> Tuple[str, str]:
    """Register Unicode TrueType fonts on Windows/Linux when available, else Helvetica."""
    global _FONT_INIT_DONE, _REGULAR_FONT, _BOLD_FONT
    if _FONT_INIT_DONE:
        return _REGULAR_FONT, _BOLD_FONT

    candidates = [
        (
            "CompetitorIQ-Regular",
            "CompetitorIQ-Bold",
            Path(r"C:\Windows\Fonts\segoeui.ttf"),
            Path(r"C:\Windows\Fonts\segoeuib.ttf"),
        ),
        (
            "CompetitorIQ-Arial",
            "CompetitorIQ-ArialBold",
            Path(r"C:\Windows\Fonts\arial.ttf"),
            Path(r"C:\Windows\Fonts\arialbd.ttf"),
        ),
        (
            "CompetitorIQ-DejaVu",
            "CompetitorIQ-DejaVuBold",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
    ]
    for reg_name, bold_name, reg_path, bold_path in candidates:
        if reg_path.exists():
            try:
                pdfmetrics.registerFont(TTFont(reg_name, str(reg_path)))
                resolved_bold = reg_name
                if bold_path.exists():
                    pdfmetrics.registerFont(TTFont(bold_name, str(bold_path)))
                    resolved_bold = bold_name
                _REGULAR_FONT = reg_name
                _BOLD_FONT = resolved_bold
                break
            except Exception as exc:
                logger.debug("Unable to register font %s: %s", reg_path, exc)

    _FONT_INIT_DONE = True
    return _REGULAR_FONT, _BOLD_FONT


def _xml_safe(text: Optional[str]) -> str:
    """Escape XML special characters so arbitrary company/article text never breaks ReportLab."""
    return escape((text or "").replace("\r\n", "\n").replace("\r", "\n"))


def _wrap_url_for_pdf(url: str) -> str:
    """Validate HTTP(S) URL scheme and escape safely for ReportLab anchor markup."""
    raw = (url or "").strip()
    escaped = _xml_safe(raw)
    if raw.lower().startswith(("http://", "https://")):
        return f'<a href="{escaped}" color="#4F46E5"><u>{escaped}</u></a>'
    return escaped


class _NumberedReportCanvas(canvas.Canvas):
    """Canvas adding crisp Page X of Y footer and provenance caption to every PDF page."""

    def __init__(self, *args, bank_id: str = "competitoriq-intel", report_id: int = 0, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[dict] = []
        self._bank_id = bank_id
        self._report_id = report_id

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int) -> None:
        reg_font, _ = _ensure_unicode_fonts()
        self.saveState()
        self.setStrokeColor(_BORDER_COLOR)
        self.setLineWidth(0.6)
        self.line(0.65 * inch, 0.58 * inch, letter[0] - 0.65 * inch, 0.58 * inch)
        self.setFont(reg_font, 8)
        self.setFillColor(_SECONDARY_SLATE)
        self.drawString(
            0.65 * inch,
            0.40 * inch,
            f"CompetitorIQ Intelligence Report #{self._report_id} | Hindsight Bank: {self._bank_id}",
        )
        self.drawRightString(
            letter[0] - 0.65 * inch,
            0.40 * inch,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def generate_report_pdf_bytes(report: ReportDetailOut) -> bytes:
    """Render a saved ReportDetailOut object into a structured enterprise PDF byte payload."""
    reg_font, bold_font = _ensure_unicode_fonts()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.78 * inch,
        title=report.title,
        author="CompetitorIQ",
    )

    base_styles = getSampleStyleSheet()
    st_kicker = ParagraphStyle(
        "CIQ_Kicker",
        parent=base_styles["Normal"],
        fontName=bold_font,
        fontSize=8.5,
        textColor=_PRIMARY_ACCENT,
        spaceAfter=3,
    )
    st_title = ParagraphStyle(
        "CIQ_Title",
        parent=base_styles["Title"],
        fontName=bold_font,
        fontSize=17,
        leading=21,
        alignment=TA_LEFT,
        textColor=_PRIMARY_DARK,
        spaceAfter=6,
    )
    st_section = ParagraphStyle(
        "CIQ_Section",
        parent=base_styles["Heading2"],
        fontName=bold_font,
        fontSize=11.5,
        leading=15,
        textColor=_PRIMARY_DARK,
        spaceBefore=10,
        spaceAfter=4,
    )
    st_subhead = ParagraphStyle(
        "CIQ_Subhead",
        parent=base_styles["Heading3"],
        fontName=bold_font,
        fontSize=9.8,
        leading=13,
        textColor=_PRIMARY_DARK,
        spaceBefore=6,
        spaceAfter=2,
    )
    st_body = ParagraphStyle(
        "CIQ_Body",
        parent=base_styles["Normal"],
        fontName=reg_font,
        fontSize=9.2,
        leading=13.5,
        textColor=_PRIMARY_DARK,
        spaceAfter=4,
    )
    st_muted = ParagraphStyle(
        "CIQ_Muted",
        parent=base_styles["Normal"],
        fontName=reg_font,
        fontSize=8.5,
        leading=12,
        textColor=_SECONDARY_SLATE,
        spaceAfter=3,
    )
    st_bullet = ParagraphStyle(
        "CIQ_Bullet",
        parent=st_body,
        leftIndent=12,
        firstLineIndent=-8,
        spaceAfter=3,
    )
    st_table_hdr = ParagraphStyle(
        "CIQ_TblHdr",
        parent=base_styles["Normal"],
        fontName=bold_font,
        fontSize=8.2,
        leading=11,
        textColor=_PRIMARY_DARK,
    )
    st_table_cell = ParagraphStyle(
        "CIQ_TblCell",
        parent=base_styles["Normal"],
        fontName=reg_font,
        fontSize=8.2,
        leading=11.2,
        textColor=_PRIMARY_DARK,
        wordWrap="CJK",
    )

    story: List[object] = []

    story.append(
        Paragraph(
            f"COMPETITORIQ INTELLIGENCE REPORT &bull; {_xml_safe(report.report_type_label.upper())}",
            st_kicker,
        )
    )
    story.append(Paragraph(_xml_safe(report.title), st_title))
    story.append(HRFlowable(width="100%", thickness=1.5, color=_PRIMARY_ACCENT, spaceAfter=8))

    gen_str = report.generated_at.strftime("%b %d, %Y %H:%M UTC")
    start_str = (
        report.analysis_start_date.strftime("%b %d, %Y")
        if report.analysis_start_date
        else "All history"
    )
    end_str = (
        report.analysis_end_date.strftime("%b %d, %Y")
        if report.analysis_end_date
        else "Present"
    )
    comp_str = ", ".join(report.selected_competitors) or "All Competitors"
    hs_recall_str = (
        f"Active ({report.hindsight.recalled_memories_count} recalled)"
        if report.hindsight.recall_success
        else ("Skipped" if not report.hindsight.recall_used else "Unavailable")
    )
    hs_reflect_str = (
        f"Active (based on {report.hindsight.reflect_based_on_count})"
        if report.hindsight.reflect_success
        else ("Skipped" if not report.hindsight.reflect_used else "Unavailable")
    )

    meta_rows = [
        [
            Paragraph("<b>Generated</b>", st_table_hdr),
            Paragraph(_xml_safe(gen_str), st_table_cell),
            Paragraph("<b>Report Type</b>", st_table_hdr),
            Paragraph(_xml_safe(report.report_type_label), st_table_cell),
        ],
        [
            Paragraph("<b>Competitors</b>", st_table_hdr),
            Paragraph(_xml_safe(comp_str), st_table_cell),
            Paragraph("<b>Analysis Period</b>", st_table_hdr),
            Paragraph(_xml_safe(f"{start_str} to {end_str}"), st_table_cell),
        ],
        [
            Paragraph("<b>Hindsight Bank</b>", st_table_hdr),
            Paragraph(_xml_safe(report.hindsight.bank_id), st_table_cell),
            Paragraph("<b>Hindsight Recall / Reflect</b>", st_table_hdr),
            Paragraph(_xml_safe(f"{hs_recall_str} | {hs_reflect_str}"), st_table_cell),
        ],
        [
            Paragraph("<b>Status / Model</b>", st_table_hdr),
            Paragraph(
                _xml_safe(f"{report.status} ({report.groq_model or 'Deterministic / Evidence-Only'})"),
                st_table_cell,
            ),
            Paragraph("<b>Verified Citations</b>", st_table_hdr),
            Paragraph(
                _xml_safe(f"{len(report.supporting_events)} MySQL events | {len(report.historical_memories)} memory refs"),
                st_table_cell,
            ),
        ],
    ]
    meta_table = Table(
        meta_rows,
        colWidths=[1.25 * inch, 2.35 * inch, 1.45 * inch, 2.15 * inch],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _SURFACE_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, _BORDER_COLOR),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 8))

    # Executive Summary
    story.append(Paragraph("Executive Summary", st_section))
    story.append(Paragraph(_xml_safe(report.executive_summary), st_body))

    # Key Developments (Verified Facts)
    story.append(Paragraph("Key Developments (Verified Source Facts)", st_section))
    if report.key_developments_facts:
        for fact in report.key_developments_facts:
            story.append(Paragraph(f"&bull; {_xml_safe(fact)}", st_bullet))
    else:
        story.append(Paragraph("Insufficient evidence available in the selected window.", st_muted))

    # Competitor-Wise Observations
    if report.competitor_observations:
        story.append(Paragraph("Competitor-Wise Observations", st_section))
        for obs in report.competitor_observations:
            block: List[object] = [
                Paragraph(
                    f"{_xml_safe(obs.competitor_name)} ({obs.event_count} verified events)",
                    st_subhead,
                )
            ]
            if obs.verified_developments:
                for dev in obs.verified_developments:
                    block.append(Paragraph(f"&bull; <b>[FACT]</b> {_xml_safe(dev)}", st_bullet))
            else:
                block.append(
                    Paragraph(
                        "&bull; Insufficient evidence available for this competitor in scope.",
                        st_muted,
                    )
                )
            block.append(
                Paragraph(
                    f"<b>[AI INTERPRETATION]</b> {_xml_safe(obs.analytical_note)}",
                    st_body,
                )
            )
            story.append(KeepTogether(block))

    # Historical Analysis
    story.append(Paragraph("Historical Analysis &amp; Longitudinal Memory", st_section))
    story.append(Paragraph(_xml_safe(report.historical_analysis), st_body))

    # Evidence-Backed Trends (AI Interpretation)
    story.append(Paragraph("Evidence-Backed Trends (AI Interpretation)", st_section))
    if report.evidence_backed_trends:
        for trend in report.evidence_backed_trends:
            story.append(Paragraph(f"&bull; {_xml_safe(trend)}", st_bullet))
    else:
        story.append(Paragraph("Insufficient evidence available to identify recurring trends.", st_muted))

    # Opportunities & Risks
    if report.opportunities_and_risks:
        story.append(Paragraph("Opportunities &amp; Competitive Risks (AI Interpretation)", st_section))
        for item in report.opportunities_and_risks:
            story.append(Paragraph(f"&bull; {_xml_safe(item)}", st_bullet))

    # Suggested Actions
    if report.suggested_actions:
        story.append(Paragraph("Suggested Actions (Recommendations)", st_section))
        for idx, act in enumerate(report.suggested_actions, start=1):
            story.append(Paragraph(f"{idx}. {_xml_safe(act)}", st_bullet))

    # Evidence Limitations
    if report.evidence_limitations:
        story.append(Paragraph("Evidence Limitations", st_section))
        story.append(Paragraph(_xml_safe(report.evidence_limitations), st_muted))

    # Sources & References Table
    story.append(Paragraph("Sources &amp; Verified References", st_section))
    if report.supporting_events:
        src_rows = [
            [
                Paragraph("<b>ID</b>", st_table_hdr),
                Paragraph("<b>Competitor &amp; Date</b>", st_table_hdr),
                Paragraph("<b>Event Title &amp; Original Source URL</b>", st_table_hdr),
            ]
        ]
        for ev in report.supporting_events:
            dt = ev.published_at or ev.collected_at
            dt_str = dt.strftime("%Y-%m-%d") if dt else "Undated"
            src_rows.append(
                [
                    Paragraph(f"#{ev.event_id}", st_table_cell),
                    Paragraph(
                        f"<b>{_xml_safe(ev.competitor_name)}</b><br/>{_xml_safe(dt_str)}",
                        st_table_cell,
                    ),
                    Paragraph(
                        f"{_xml_safe(ev.title)}<br/>{_wrap_url_for_pdf(ev.source_url)}",
                        st_table_cell,
                    ),
                ]
            )
        src_table = Table(
            src_rows,
            colWidths=[0.55 * inch, 1.65 * inch, 5.0 * inch],
            repeatRows=1,
        )
        src_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _SURFACE_BG),
                    ("GRID", (0, 0), (-1, -1), 0.5, _BORDER_COLOR),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(src_table)
    else:
        story.append(Paragraph("No direct MySQL source events were attached to this report.", st_muted))

    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedReportCanvas(
            *args,
            bank_id=report.hindsight.bank_id,
            report_id=report.id,
            **kwargs,
        ),
    )
    return buffer.getvalue()
