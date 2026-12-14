"""Hisobotlar: istalgan davr (kun, oy, 2-3 oy...) va mahsulot bo'yicha kunlik statistika."""
from datetime import date, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..excel import Qty, add_sheet, new_workbook, workbook_response
from ..models import Product, User
from ..pdf import fmt_qty_pdf, pdf_response
from ..services import branch_period_sums, period_report, product_daily
from ..web import (
    active_branches,
    current_user,
    fmt_date,
    last_day_of_month,
    month_name,
    parse_date,
    parse_int,
    render,
    resolve_branch,
    today,
    weekday,
)

router = APIRouter()

PRESETS = [
    ("today", "Bugun"), ("yesterday", "Kecha"), ("week", "Oxirgi 7 kun"), ("month", "Shu oy"),
    ("prev", "O'tgan oy"), ("30", "Oxirgi 30 kun"), ("2m", "Oxirgi 2 oy"), ("3m", "Oxirgi 3 oy"),
]
MAX_DAYS = 1100


def _month_start(d: date, back: int) -> date:
    y, m = d.year, d.month - back
    while m < 1:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def preset_range(key: str, t: date):
    if key == "today":
        return t, t
    if key == "yesterday":
        return t - timedelta(days=1), t - timedelta(days=1)
    if key == "week":
        return t - timedelta(days=6), t
    if key == "month":
        return t.replace(day=1), t
    if key == "prev":
        s = _month_start(t, 1)
        return s, last_day_of_month(s.year, s.month)
    if key == "30":
        return t - timedelta(days=29), t
    if key == "2m":
        return _month_start(t, 1), t
    if key == "3m":
        return _month_start(t, 2), t
    return None


def resolve_range(preset: str, month: str, start: str, end: str):
    t = today()
    if preset and preset_range(preset, t):
        s, e = preset_range(preset, t)
        return s, e, preset
    if month:
        try:
            y, m = (int(x) for x in month.split("-")[:2])
            return date(y, m, 1), last_day_of_month(y, m), ""
        except ValueError:
            pass
    s, e = parse_date(start), parse_date(end)
    if s and e:
        if s > e:
            s, e = e, s
        if (e - s).days > MAX_DAYS:
            s = e - timedelta(days=MAX_DAYS)
        return s, e, ""
    s, e = preset_range("month", t)
    return s, e, "month"


def _label(b) -> str:
    return b.name if b else "Barcha filiallar"


@router.get("/reports")
def report(
    request: Request, preset: str = "", month: str = "", start: str = "", end: str = "", branch: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    s, e, active = resolve_range(preset, month, start, end)
    b = resolve_branch(db, user, branch, allow_all=True)
    data = period_report(db, b.id if b else None, s, e)
    branches = active_branches(db) if user.is_super else []
    by_branch = branch_period_sums(db, s, e) if (user.is_super and b is None) else None
    params = {"start": s.isoformat(), "end": e.isoformat(), "branch": b.id if b else ""}
    return render(
        request, "report.html", nav="reports", data=data, start=s, end=e, preset=active, presets=PRESETS,
        branch=b, branches=branches, by_branch=by_branch, qs=urlencode(params), month=month,
    )


@router.get("/reports.xlsx")
def report_excel(
    preset: str = "", month: str = "", start: str = "", end: str = "", branch: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    s, e, _ = resolve_range(preset, month, start, end)
    b = resolve_branch(db, user, branch, allow_all=True)
    data = period_report(db, b.id if b else None, s, e)
    intro = [f"Hisobot: {fmt_date(s)} – {fmt_date(e)} · {_label(b)}", f"Kunlar soni: {data['days']}"]
    wb = new_workbook()
    add_sheet(wb, "Hisobot",
              ["Mahsulot", "Birlik", "Boshlang'ich qoldiq", "Kirim", "Chiqim", "Yakuniy qoldiq",
               "O'rtacha kunlik chiqim"],
              [[r["product"].name, r["product"].unit, Qty(r["opening"]), Qty(r["inc"]), Qty(r["out"]),
                Qty(r["closing"]), Qty(r["avg_out"])] for r in data["rows"]], intro)
    if len(data["months"]) > 1:
        headers = ["Mahsulot", "Birlik"]
        for y, m in data["months"]:
            headers += [f"{month_name(y, m)} kirim", f"{month_name(y, m)} chiqim"]
        rows = []
        for r in data["rows"]:
            row = [r["product"].name, r["product"].unit]
            for i, o in r["months"]:
                row += [Qty(i), Qty(o)]
            rows.append(row)
        add_sheet(wb, "Oylar bo'yicha", headers, rows, intro)
    if user.is_super and b is None:
        branches = active_branches(db)
        sums = branch_period_sums(db, s, e)
        for title, idx in (("Filiallar - chiqim", 1), ("Filiallar - kirim", 0)):
            add_sheet(wb, title, ["Mahsulot", "Birlik"] + [x.name for x in branches],
                      [[r["product"].name, r["product"].unit]
                       + [Qty(sums.get((x.id, r["product"].id), (0, 0))[idx]) for x in branches]
                       for r in data["rows"]], intro)
    return workbook_response(wb, f"hisobot_{s:%Y%m%d}_{e:%Y%m%d}.xlsx")


@router.get("/reports.pdf")
def report_pdf(
    preset: str = "", month: str = "", start: str = "", end: str = "", branch: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    s, e, _ = resolve_range(preset, month, start, end)
    b = resolve_branch(db, user, branch, allow_all=True)
    data = period_report(db, b.id if b else None, s, e)
    title = f"Hisobot: {fmt_date(s)} - {fmt_date(e)}"
    intro = [f"{_label(b)} · Kunlar soni: {data['days']}"]
    headers = ["Mahsulot", "Birlik", "Boshlang'ich qoldiq", "Kirim", "Chiqim", "Yakuniy qoldiq",
               "O'rtacha kunlik chiqim"]
    rows = [[r["product"].name, r["product"].unit, fmt_qty_pdf(r["opening"]), fmt_qty_pdf(r["inc"]),
             fmt_qty_pdf(r["out"]), fmt_qty_pdf(r["closing"]), fmt_qty_pdf(r["avg_out"])]
            for r in data["rows"]]
    return pdf_response(f"hisobot_{s:%Y%m%d}_{e:%Y%m%d}.pdf", title, intro, headers, rows,
                        right_cols={2, 3, 4, 5, 6})


def _product(db: Session, raw) -> Product | None:
    pid = parse_int(raw)
    p = db.get(Product, pid) if pid else None
    return p or db.scalars(select(Product).where(Product.is_active.is_(True))
                           .order_by(Product.category, Product.name)).first()


@router.get("/reports/product")
def report_product(
    request: Request, product: str = "", preset: str = "", month: str = "", start: str = "", end: str = "",
    branch: str = "", user: User = Depends(current_user), db: Session = Depends(get_db),
):
    s, e, active = resolve_range(preset, month, start, end)
    b = resolve_branch(db, user, branch, allow_all=True)
    p = _product(db, product)
    opening, rows = product_daily(db, b.id if b else None, p.id, s, e) if p else (0, [])
    params = {"product": p.id if p else "", "start": s.isoformat(), "end": e.isoformat(), "branch": b.id if b else ""}
    tin, tout = sum(r["inc"] for r in rows), sum(r["out"] for r in rows)
    return render(
        request, "report_product.html", nav="reports", product=p, opening=opening, rows=rows,
        total_in=tin, total_out=tout, closing=rows[-1]["closing"] if rows else opening,
        max_out=max([r["out"] for r in rows] + [1]), avg_out=round(tout / len(rows)) if rows else 0,
        start=s, end=e, preset=active, presets=PRESETS, branch=b, month=month,
        branches=active_branches(db) if user.is_super else [], qs=urlencode(params),
        products=list(db.scalars(select(Product).order_by(Product.category, Product.name))),
    )


@router.get("/reports/product.xlsx")
def report_product_excel(
    product: str = "", preset: str = "", month: str = "", start: str = "", end: str = "", branch: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    s, e, _ = resolve_range(preset, month, start, end)
    b = resolve_branch(db, user, branch, allow_all=True)
    p = _product(db, product)
    opening, rows = product_daily(db, b.id if b else None, p.id, s, e) if p else (0, [])
    wb = new_workbook()
    add_sheet(wb, "Kunlik",
              ["Sana", "Hafta kuni", "Kirim", "Chiqim", "Kun oxiridagi qoldiq"],
              [[fmt_date(r["day"]), weekday(r["day"]), Qty(r["inc"]), Qty(r["out"]), Qty(r["closing"])]
               for r in rows],
              [f"{p.name if p else ''} ({p.unit if p else ''}) · {fmt_date(s)} – {fmt_date(e)} · {_label(b)}",
               f"Boshlang'ich qoldiq: {round(opening / 1000, 3)}"])
    return workbook_response(wb, f"mahsulot_{p.id if p else 0}_{s:%Y%m%d}_{e:%Y%m%d}.xlsx")


@router.get("/reports/product.pdf")
def report_product_pdf(
    product: str = "", preset: str = "", month: str = "", start: str = "", end: str = "", branch: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    s, e, _ = resolve_range(preset, month, start, end)
    b = resolve_branch(db, user, branch, allow_all=True)
    p = _product(db, product)
    opening, rows = product_daily(db, b.id if b else None, p.id, s, e) if p else (0, [])
    title = f"{p.name if p else ''} ({p.unit if p else ''}): {fmt_date(s)} - {fmt_date(e)}"
    intro = [f"{_label(b)} · Boshlang'ich qoldiq: {fmt_qty_pdf(opening)}"]
    headers = ["Sana", "Hafta kuni", "Kirim", "Chiqim", "Kun oxiridagi qoldiq"]
    data = [[fmt_date(r["day"]), weekday(r["day"]), fmt_qty_pdf(r["inc"]), fmt_qty_pdf(r["out"]),
             fmt_qty_pdf(r["closing"])] for r in rows]
    return pdf_response(f"mahsulot_{p.id if p else 0}_{s:%Y%m%d}_{e:%Y%m%d}.pdf", title, intro, headers, data,
                        right_cols={2, 3, 4})
