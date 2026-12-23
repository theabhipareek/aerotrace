"""PDF report generator for AeroTrace CPCB NAQI assessments."""

from __future__ import annotations

import io
import re
from datetime import date, datetime, time
from typing import Dict, Optional

import pandas as pd
from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from aqi_engine import IST, AQIResult

# The built-in PDF fonts cannot draw these, so spell them in plain characters
_PDF_CHARS = str.maketrans({
    **{chr(0x2080 + d): str(d) for d in range(10)},
    "\u2264": "<=", "\u2265": ">=", "\u2192": "->", "\u21d2": "=>",
    "\u2212": "-", "\u207b": "-", "\u20b9": "Rs ", "\u03bc": "\u00b5",
})


def _escape(text: str) -> str:
    return (
        text.translate(_PDF_CHARS)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def build_pdf_report(
    result: AQIResult,
    df_res: pd.DataFrame,
    case_type: str,
    obs_date: date,
    obs_time: Optional[time] = None,
    station_name: Optional[str] = None,
    city_name: Optional[str] = None,
    mitigation_text: str = "",
    epa_data: Optional[Dict[str, object]] = None,
    ai_report: Optional[str] = None,
) -> bytes:
    """Build a formatted PDF report and return raw PDF bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="AeroTrace Air Quality Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AeroTitle",
        parent=styles["Heading1"],
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#101828"),
        spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "AeroH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        leading=16,
        textColor=colors.HexColor("#155dfc"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "AeroBody",
        parent=styles["BodyText"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#101828"),
        spaceAfter=4,
    )
    muted_style = ParagraphStyle(
        "AeroMuted",
        parent=styles["BodyText"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#6a7282"),
    )

    story = []
    story.append(Paragraph("AeroTrace - CPCB NAQI Assessment Report", title_style))

    if case_type == "Observed Station Data":
        time_str = f" {obs_time.strftime('%H:%M')} IST" if obs_time else ""
        station = _escape(station_name or "Not specified")
        city = _escape(city_name or "city not specified")
        meta_line = f"Case: Observed Station Data | Station: {station}, {city} | Observed: {obs_date}{time_str}"
    else:
        meta_line = f"Case: Hypothetical Scenario | Date: {obs_date}"
    story.append(Paragraph(meta_line, muted_style))
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("1. Overall Air Quality Summary", h2_style))
    story.append(
        Paragraph(
            f"<b>Overall CPCB NAQI:</b> {result.overall_aqi:.2f} (~{result.rounded_aqi}) &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Category:</b> {_escape(result.category or '')} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Dominant Pollutant:</b> {_escape(result.dominant_pollutant or '')}",
            body_style,
        )
    )
    story.append(Paragraph(f"<b>Health Advisory:</b> {_escape(result.health_advisory or '')}", body_style))
    if mitigation_text:
        story.append(Paragraph(f"<b>Mitigation Context:</b> {_escape(mitigation_text)}", body_style))

    if epa_data and epa_data.get("valid"):
        story.append(
            Paragraph(
                f"<b>US-EPA AQI Comparison:</b> {epa_data['rounded_aqi']} ({_escape(str(epa_data['category']))}) "
                f"| Dominant: {_escape(str(epa_data['dominant_pollutant']))}"
                + (
                    f" | Not compared: {_escape(', '.join(epa_data['excluded']))}"
                    if epa_data.get("excluded")
                    else ""
                ),
                body_style,
            )
        )

    story.append(Paragraph("2. Pollutant Concentrations & Sub-Indices", h2_style))
    table_data = [["Pollutant", "Conc.", "Unit", "B_LO - B_HI", "I_LO - I_HI", "Sub-Index", "Category", "Dom."]]
    for _, r in df_res.iterrows():
        table_data.append(
            [
                str(r["Pollutant"]),
                str(r["Concentration"]),
                str(r["Unit"]),
                str(r["B_LO - B_HI"]),
                str(r["I_LO - I_HI"]),
                f"{float(r['Sub-Index']):.2f}",
                str(r["Category"]),
                str(r["Dominant"]),
            ]
        )

    tbl = Table(table_data, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f4f5f8")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#101828")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d5d9e2")),
                ("ALIGN", (1, 1), (5, -1), "CENTER"),
                ("ALIGN", (7, 1), (7, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(tbl)

    # Native ReportLab horizontal bar chart of sub-indices
    if not df_res.empty:
        story.append(Spacer(1, 5 * mm))
        labels = [str(x) for x in df_res["Pollutant"].tolist()]
        values = [float(x) for x in df_res["Sub-Index"].tolist()]
        chart_height = max(110, 22 * len(labels) + 36)
        drawing = Drawing(460, chart_height)
        bc = HorizontalBarChart()
        bc.x = 55
        bc.y = 20
        bc.width = 380
        bc.height = chart_height - 35
        bc.data = [values]
        bc.categoryAxis.categoryNames = labels
        bc.categoryAxis.labels.fontSize = 8
        bc.valueAxis.valueMin = 0
        bc.valueAxis.valueMax = max(500, int(max(values) + 20))
        bc.valueAxis.valueStep = 100
        bc.valueAxis.labels.fontSize = 8
        bc.bars[0].fillColor = colors.HexColor("#155dfc")
        bc.bars[0].strokeColor = colors.HexColor("#155dfc")
        drawing.add(bc)
        story.append(drawing)

    if ai_report and ai_report.strip():
        story.append(Paragraph("3. AI Diagnostic Analysis", h2_style))
        for raw_line in ai_report.strip().splitlines():
            clean = raw_line.strip()
            if not clean:
                continue
            if clean.startswith("#"):
                heading_txt = _escape(clean.lstrip("#").replace("**", "").strip())
                story.append(Paragraph(f"<b>{heading_txt}</b>", body_style))
            else:
                is_bullet = bool(re.match(r"^[-*]\s+", clean))
                plain = re.sub(r"^[-*]\s+", "", clean)
                escaped = _escape(plain)
                escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
                prefix = "&bull; " if is_bullet else ""
                story.append(Paragraph(f"{prefix}{escaped}", body_style))

    story.append(Spacer(1, 8 * mm))
    generated_ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
    citation = f"Generated at {generated_ts} from AeroTrace (CPCB NAQI Simulator) | {meta_line}"
    story.append(Paragraph(citation, muted_style))

    doc.build(story)
    return buf.getvalue()
