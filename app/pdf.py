"""PDF hisobotlarini yaratish."""
import io

from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BRAND = colors.HexColor("#0D5E52")
STRIPE = colors.HexColor("#F3F6F5")
LINE = colors.HexColor("#D8DEDC")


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


def pdf_response(filename: str, title: str, intro: list[str], headers: list[str], rows: list[list]) -> StreamingResponse:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4), title=title,
        topMargin=14 * mm, bottomMargin=14 * mm, leftMargin=12 * mm, rightMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    story = [Paragraph(title, ParagraphStyle(
        "h1", parent=styles["Heading1"], textColor=BRAND, fontSize=15, spaceAfter=4,
    ))]
    for line in intro:
        story.append(Paragraph(line, ParagraphStyle(
            "intro", parent=styles["Normal"], textColor=colors.HexColor("#556"),
        )))
    story.append(Spacer(1, 10))
    data = [headers] + [[str(c) for c in row] for row in rows]
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, LINE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, STRIPE]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
