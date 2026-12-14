"""Kirim, chiqim va kun oxiridagi qoldiqni sanash (bir nechta mahsulot bir formada)."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import KIND_IN, KIND_OUT, Branch, Movement, Product, User
from ..services import balances, lock_branch, min_future_balance
from ..web import (
    active_branches,
    audit,
    current_user,
    flash,
    fmt_date,
    fmt_qty,
    parse_date,
    parse_qty,
    render,
    resolve_branch,
    today,
)

router = APIRouter()

KINDS = {"in": "Kirim", "out": "Chiqim", "count": "Qoldiq sanash"}


def _products(db: Session) -> list[Product]:
    return list(db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.category, Product.name)))


def date_window(user: User) -> tuple[date | None, date]:
    """Superuser istalgan o'tgan sanani tanlaydi; filial admini — oxirgi BACKDATE_DAYS kun."""
    t = today()
    return (None if user.is_super else t - timedelta(days=settings.backdate_days)), t


def _render(request, db, user, kind, branch, day, values=None, errors=None, note="", general=None, status=200):
    lo, hi = date_window(user)
    return render(
        request, "entry.html", status_code=status, nav=kind, kind=kind, kinds=KINDS, branch=branch,
        branches=active_branches(db) if user.is_super else [], day=day, min_day=lo, max_day=hi,
        products=_products(db), bal=balances(db, branch.id, upto=day), values=values or {},
        errors=errors or {}, note=note, general=general,
    )


@router.get("/entry")
def entry_page(
    request: Request, kind: str = "in", day: str = "", branch: str = "",
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    if kind not in KINDS:
        kind = "in"
    b = resolve_branch(db, user, branch, allow_all=False)
    if b is None:
        flash(request, "Avval kamida bitta filial yarating.", "info")
        return RedirectResponse("/admin/branches", status_code=303)
    lo, hi = date_window(user)
    d = parse_date(day, hi)
    d = min(d, hi)
    if lo and d < lo:
        d = lo
    return _render(request, db, user, kind, b, d)


@router.post("/entry")
async def entry_save(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    form = await request.form()
    kind = str(form.get("kind") or "")
    if kind not in KINDS:
        raise HTTPException(status_code=400, detail="Noto'g'ri amal turi.")
    b: Branch | None = resolve_branch(db, user, form.get("branch"), allow_all=False)
    if b is None or not b.is_active:
        raise HTTPException(status_code=400, detail="Filial topilmadi yoki faol emas.")

    lo, hi = date_window(user)
    d = parse_date(form.get("day"))
    note = str(form.get("note") or "").strip()[:200]
    products = _products(db)
    values = {p.id: str(form.get(f"q_{p.id}") or "").strip() for p in products}

    def again(general=None, errors=None):
        return _render(request, db, user, kind, b, d or hi, values, errors, note, general, status=422)

    if d is None or d > hi:
        d = None
        return again("Sana noto'g'ri. Kelajakdagi sanani tanlab bo'lmaydi.")
    if lo and d < lo:
        return again(f"Siz faqat oxirgi {settings.backdate_days} kun uchun yozuv kirita olasiz. "
                     "Eski sanaga yozuv kerak bo'lsa, superuserga murojaat qiling.")

    errors: dict[int, str] = {}
    parsed: dict[int, int] = {}
    for p in products:
        try:
            q = parse_qty(values[p.id])
        except ValueError as exc:
            errors[p.id] = str(exc)
            continue
        if q is None or (q == 0 and kind != "count"):
            continue
        parsed[p.id] = q
    if errors:
        return again("Ba'zi qatorlarda xato bor — qizil bilan belgilangan.", errors)
    if not parsed:
        return again("Hech bo'lmasa bitta mahsulot miqdorini kiriting.")

    lock_branch(db, b.id)  # shu filialga bir vaqtda faqat bitta yozuv saqlanadi
    created: list[Movement] = []
    for p in products:
        if p.id not in parsed:
            continue
        q = parsed[p.id]
        if kind == "in":
            created.append(Movement(branch_id=b.id, product_id=p.id, kind=KIND_IN, qty_milli=q,
                                    day=d, note=note, created_by=user.id))
            continue
        if kind == "count":
            expected = balances(db, b.id, upto=d, product_id=p.id).get(p.id, 0)
            if q > expected:
                errors[p.id] = (f"Sanalgan qoldiq hisobdagidan ({fmt_qty(expected)} {p.unit}) ko'p. "
                                "Kirim kiritilmagan bo'lishi mumkin — avval kirimni kiriting.")
                continue
            out_q = expected - q
            if out_q == 0:
                continue
            row_note = f"Qoldiq sanash: hisobda {fmt_qty(expected)}, sanalgan {fmt_qty(q)} {p.unit}"
            if note:
                row_note += f". {note}"
        else:
            out_q, row_note = q, note
        available = min_future_balance(db, b.id, p.id, d)
        if out_q > available:
            errors[p.id] = f"Qoldiq yetarli emas: mavjud {fmt_qty(max(available, 0))} {p.unit}."
            continue
        created.append(Movement(branch_id=b.id, product_id=p.id, kind=KIND_OUT, qty_milli=out_q,
                                day=d, note=row_note[:255], created_by=user.id))

    if errors:
        db.rollback()
        return again("Hech narsa saqlanmadi. Qizil bilan belgilangan qatorlarni to'g'rilang.", errors)
    if not created:
        db.rollback()
        flash(request, "Sanalgan qoldiq hisob bilan bir xil — o'zgarish yo'q.", "info")
        return RedirectResponse(f"/entry?kind={kind}&day={d.isoformat()}&branch={b.id}", status_code=303)

    db.add_all(created)
    audit(db, request, user, f"entry_{kind}",
          f"{KINDS[kind]}: {len(created)} ta yozuv, {b.name}, {fmt_date(d)}")
    db.commit()
    flash(request, f"{KINDS[kind]} saqlandi: {len(created)} ta mahsulot · {b.name} · {fmt_date(d)}.")
    return RedirectResponse(f"/movements?branch={b.id}&start={d.isoformat()}&end={d.isoformat()}",
                            status_code=303)
