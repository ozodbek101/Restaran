"""Harakatlar tarixi (barcha kirim-chiqimlar) va xato yozuvni bekor qilish."""
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from reportlab.lib.units import mm
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..excel import Qty, add_sheet, new_workbook, workbook_response
from ..models import KIND_IN, Movement, Product, User, utcnow
from ..pdf import fmt_qty_pdf, pdf_response
from ..services import lock_branch, min_future_balance
from ..web import (
    KIND_LABELS,
    active_branches,
    audit,
    current_user,
    flash,
    fmt_date,
    fmt_dt,
    fmt_qty,
    parse_date,
    parse_int,
    render,
    resolve_branch,
    today,
)

router = APIRouter()
PAGE_SIZE = 50


def can_cancel(user: User, m: Movement) -> bool:
    if m.cancelled_at is not None:
        return False
    if user.is_super:
        return True
    return m.branch_id == user.branch_id and m.day >= today() - timedelta(days=settings.backdate_days)


def _filters(db: Session, user: User, start, end, kind, product, branch, status):
    b = resolve_branch(db, user, branch, allow_all=True)
    t = today()
    s = parse_date(start, t - timedelta(days=6))
    e = parse_date(end, t)
    if s > e:
        s, e = e, s
    stmt = select(Movement).where(Movement.day >= s, Movement.day <= e)
    if b is not None:
        stmt = stmt.where(Movement.branch_id == b.id)
    if kind in ("in", "out"):
        stmt = stmt.where(Movement.kind == kind)
    pid = parse_int(product)
    if pid:
        stmt = stmt.where(Movement.product_id == pid)
    if status == "active":
        stmt = stmt.where(Movement.cancelled_at.is_(None))
    elif status == "cancelled":
        stmt = stmt.where(Movement.cancelled_at.is_not(None))
    params = {"start": s.isoformat(), "end": e.isoformat(), "kind": kind if kind in ("in", "out") else "",
              "product": pid or "", "branch": b.id if b else "", "status": status}
    return stmt, b, s, e, params


@router.get("/movements")
def movements(
    request: Request, start: str = "", end: str = "", kind: str = "", product: str = "",
    branch: str = "", status: str = "", page: str = "1",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    stmt, b, s, e, params = _filters(db, user, start, end, kind, product, branch, status)
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    pages = max(1, -(-total // PAGE_SIZE))
    pg = min(max(parse_int(page) or 1, 1), pages)
    items = list(db.scalars(stmt.order_by(Movement.day.desc(), Movement.id.desc())
                            .offset((pg - 1) * PAGE_SIZE).limit(PAGE_SIZE)))
    return render(
        request, "movements.html", nav="movements", items=items, total=total, page=pg, pages=pages,
        params=params, qs=urlencode(params), branch=b, start=s, end=e,
        branches=active_branches(db) if user.is_super else [],
        products=list(db.scalars(select(Product).order_by(Product.category, Product.name))),
        can_cancel={m.id: can_cancel(user, m) for m in items},
    )


@router.get("/movements.xlsx")
def movements_excel(
    start: str = "", end: str = "", kind: str = "", product: str = "", branch: str = "", status: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    stmt, b, s, e, _ = _filters(db, user, start, end, kind, product, branch, status)
    items = db.scalars(stmt.order_by(Movement.day, Movement.id).limit(200_000))
    rows = [[fmt_date(m.day), m.branch.name, m.product.name, m.product.unit, KIND_LABELS[m.kind],
             Qty(m.qty_milli), m.note, m.creator.display_name, fmt_dt(m.created_at),
             "Bekor qilingan" if m.cancelled_at else "", m.cancel_reason] for m in items]
    wb = new_workbook()
    add_sheet(wb, "Harakatlar",
              ["Sana", "Filial", "Mahsulot", "Birlik", "Turi", "Miqdor", "Izoh", "Kiritgan",
               "Kiritilgan vaqt", "Holat", "Bekor qilish sababi"],
              rows, intro=[f"Harakatlar: {fmt_date(s)} – {fmt_date(e)} · {b.name if b else 'Barcha filiallar'}"])
    return workbook_response(wb, f"harakatlar_{s:%Y%m%d}_{e:%Y%m%d}.xlsx")


@router.get("/movements.pdf")
def movements_pdf(
    start: str = "", end: str = "", kind: str = "", product: str = "", branch: str = "", status: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    stmt, b, s, e, _ = _filters(db, user, start, end, kind, product, branch, status)
    items = db.scalars(stmt.order_by(Movement.day, Movement.id).limit(5_000))
    title = f"Harakatlar: {fmt_date(s)} - {fmt_date(e)}"
    intro = [b.name if b else "Barcha filiallar"]
    headers = ["Sana", "Filial", "Mahsulot", "Birlik", "Turi", "Miqdor", "Izoh", "Kiritgan",
               "Kiritilgan vaqt", "Holat", "Sabab"]
    rows = [[fmt_date(m.day), m.branch.name, m.product.name, m.product.unit, KIND_LABELS[m.kind],
             fmt_qty_pdf(m.qty_milli), m.note, m.creator.display_name, fmt_dt(m.created_at),
             "Bekor qilingan" if m.cancelled_at else "Faol", m.cancel_reason] for m in items]
    col_widths = [w * mm for w in (18, 20, 36, 13, 15, 16, 34, 26, 28, 22, 30)]
    return pdf_response(f"harakatlar_{s:%Y%m%d}_{e:%Y%m%d}.pdf", title, intro, headers, rows,
                        col_widths=col_widths, right_cols={5})


def _get_movement(db: Session, user: User, mid: int) -> Movement:
    m = db.get(Movement, mid)
    if m is None or (not user.is_super and m.branch_id != user.branch_id):
        raise HTTPException(status_code=404)
    return m


@router.get("/movements/{mid}/cancel")
def cancel_page(request: Request, mid: int, back: str = "",
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _get_movement(db, user, mid)
    return render(request, "cancel.html", nav="movements", m=m, allowed=can_cancel(user, m),
                  back=back if back.startswith("/movements") else "/movements", error=None)


@router.post("/movements/{mid}/cancel")
def cancel_save(request: Request, mid: int, reason: str = Form(""), back: str = Form("/movements"),
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _get_movement(db, user, mid)
    back = back if back.startswith("/movements") else "/movements"
    reason = reason.strip()[:255]

    def again(error):
        return render(request, "cancel.html", status_code=422, nav="movements", m=m,
                      allowed=can_cancel(user, m), back=back, error=error)

    if not can_cancel(user, m):
        return again("Bu yozuvni bekor qilish huquqingiz yo'q.")
    if len(reason) < 3:
        return again("Bekor qilish sababini yozing.")
    lock_branch(db, m.branch_id)
    db.refresh(m)
    if m.cancelled_at is not None:
        return again("Bu yozuv allaqachon bekor qilingan.")
    if m.kind == KIND_IN:
        available = min_future_balance(db, m.branch_id, m.product_id, m.day)
        if m.qty_milli > available:
            db.rollback()
            return again("Bu kirimni bekor qilib bo'lmaydi: undan keyin shu mahsulotdan chiqim qilingan va "
                         "qoldiq manfiy bo'lib qoladi. Avval o'sha chiqimlarni bekor qiling.")
    m.cancelled_at = utcnow()
    m.cancelled_by = user.id
    m.cancel_reason = reason
    audit(db, request, user, "cancel",
          f"#{m.id} {KIND_LABELS[m.kind]} {m.product.name} {fmt_qty(m.qty_milli)} {m.product.unit}, "
          f"{m.branch.name}, {fmt_date(m.day)}. Sabab: {reason}")
    db.commit()
    flash(request, "Yozuv bekor qilindi. U tarixda saqlanib qoladi, lekin hisobga kirmaydi.")
    return RedirectResponse(back, status_code=303)
