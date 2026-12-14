"""Excel (.xlsx) fayllarini yaratish."""
import io

from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="0D5E52")
HEADER_FONT = Font(bold=True, color="FFFFFF")


class Qty(int):
    """Milli birlikdagi miqdor: Excel'ga oddiy son (2,5) bo'lib yoziladi."""


def new_workbook() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def add_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], intro: list[str] = ()):
    ws = wb.create_sheet(title=title[:31])
    r = 1
    for line in intro:
        ws.cell(row=r, column=1, value=line).font = Font(bold=(r == 1))
        r += 1
    if intro:
        r += 1
    for c, text in enumerate(headers, start=1):
        cell = ws.cell(row=r, column=c, value=text)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = ws.cell(row=r + 1, column=1)
    widths = [len(str(h)) for h in headers]
    for row in rows:
        r += 1
        for c, value in enumerate(row, start=1):
            if isinstance(value, Qty):
                value = round(int(value) / 1000, 3)
            ws.cell(row=r, column=c, value=value)
            widths[c - 1] = max(widths[c - 1], len(str(value)) if value is not None else 0)
    for c, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(c)].width = min(max(w + 2, 8), 50)
    return ws


def workbook_response(wb: Workbook, filename: str) -> StreamingResponse:
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
