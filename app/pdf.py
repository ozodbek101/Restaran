"""PDF hisobotlarini yaratish."""
import io
from xml.sax.saxutils import escape

from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BRAND = colors.HexColor("#0D5E52")
STRIPE = colors.HexColor("#F3F6F5")
LINE = colors.HexColor("#D8DEDC")

_CELL = ParagraphStyle("pdf-cell", fontName="Helvetica", fontSize=8, leading=10)
_CELL_R = ParagraphStyle("pdf-cell-r", parent=_CELL, alignment=TA_RIGHT)
_HEAD = ParagraphStyle("pdf-head", fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=colors.white)
_HEAD_R = ParagraphStyle("pdf-head-r", parent=_HEAD, alignment=TA_RIGHT)


def fmt_qty_pdf(milli) -> str:
    """web.fmt_qty bilan bir xil, lekin PDF shriftida chizilmaydigan minus belgisi o'rniga oddiy tire."""
    if milli is None:
        return ""
    milli = int(milli)
    sign = "-" if milli < 0 else ""
    whole, frac = divmod(abs(milli), 1000)
    text = f"{whole:,}".replace(",", " ")
    if frac:
        text += "," + f"{frac:03d}".rstrip("0")
    return sign + text


def _cell(value, right: bool, header: bool) -> Paragraph:
    text = escape(str(value)) if value not in (None, "") else ""
    style = (_HEAD_R if right else _HEAD) if header else (_CELL_R if right else _CELL)
    return Paragraph(text, style)


def pdf_response(filename: str, title: str, intro: list[str], headers: list[str], rows: list[list],
                  col_widths: list[float] | None = None, right_cols=()) -> StreamingResponse:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4), title=title,
        topMargin=14 * mm, bottomMargin=14 * mm, leftMargin=10 * mm, rightMargin=10 * mm,
    )
    styles = getSampleStyleSheet()
    story = [Paragraph(escape(title), ParagraphStyle(
        "h1", parent=styles["Heading1"], textColor=BRAND, fontSize=15, spaceAfter=4,
    ))]
    for line in intro:
        story.append(Paragraph(escape(line), ParagraphStyle(
            "intro", parent=styles["Normal"], textColor=colors.HexColor("#556"),
        )))
    story.append(Spacer(1, 10))

    data = [[_cell(h, i in right_cols, True) for i, h in enumerate(headers)]]
    for row in rows:
        data.append([_cell(v, i in right_cols, False) for i, v in enumerate(row)])

    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("GRID", (0, 0), (-1, -1), 0.5, LINE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, STRIPE]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
