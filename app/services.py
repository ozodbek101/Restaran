"""Ombor hisob-kitobi: qoldiq, kunlik va davriy hisobotlar.

Qoldiq hech qayerda alohida saqlanmaydi: u har safar bekor qilinmagan
kirim va chiqimlardan hisoblanadi. Shuning uchun u hech qachon "buzilmaydi".
"""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session

from .models import KIND_IN, KIND_OUT, Branch, Movement, Product


def _signed():
    return case((Movement.kind == KIND_IN, Movement.qty_milli), else_=-Movement.qty_milli)


def _sum_kind(kind: str):
    return func.coalesce(func.sum(case((Movement.kind == kind, Movement.qty_milli), else_=0)), 0)


def _active(stmt, branch_id: int | None):
    stmt = stmt.where(Movement.cancelled_at.is_(None))
    if branch_id is not None:
        stmt = stmt.where(Movement.branch_id == branch_id)
    return stmt


def lock_branch(db: Session, branch_id: int) -> None:
    """Filial bo'yicha yozishni navbatga qo'yadi (bir vaqtda ikki yozuv qoldiqni buzmasligi uchun).

    SQLite'da bu tranzaksiyani yozish qulfi bilan boshlaydi, PostgreSQL'da filial qatorini qulflaydi.
    """
    db.execute(
        update(Branch)
        .where(Branch.id == branch_id)
        .values(is_active=Branch.is_active)
        .execution_options(synchronize_session=False)
    )


def balances(
    db: Session,
    branch_id: int | None = None,
    *,
    upto: date | None = None,
    before: date | None = None,
    product_id: int | None = None,
) -> dict[int, int]:
    """Mahsulot -> qoldiq (milli). upto: shu kun oxirigacha, before: shu kundan oldingacha."""
    stmt = _active(
        select(Movement.product_id, func.sum(_signed())).group_by(Movement.product_id), branch_id
    )
    if upto is not None:
        stmt = stmt.where(Movement.day <= upto)
    if before is not None:
        stmt = stmt.where(Movement.day < before)
    if product_id is not None:
        stmt = stmt.where(Movement.product_id == product_id)
    return {pid: int(total or 0) for pid, total in db.execute(stmt)}


def branch_product_balances(db: Session) -> dict[tuple[int, int], int]:
    """(filial, mahsulot) -> joriy qoldiq."""
    stmt = _active(
        select(Movement.branch_id, Movement.product_id, func.sum(_signed())).group_by(
            Movement.branch_id, Movement.product_id
        ),
        None,
    )
    return {(bid, pid): int(total or 0) for bid, pid, total in db.execute(stmt)}


def daily_sums(
    db: Session, branch_id: int | None, start: date, end: date, product_id: int | None = None
) -> list[tuple[int, date, int, int]]:
    """[(mahsulot, kun, kirim, chiqim)] — davr ichidagi har bir kun uchun."""
    stmt = _active(
        select(Movement.product_id, Movement.day, _sum_kind(KIND_IN), _sum_kind(KIND_OUT))
        .where(Movement.day >= start, Movement.day <= end)
        .group_by(Movement.product_id, Movement.day)
        .order_by(Movement.day),
        branch_id,
    )
    if product_id is not None:
        stmt = stmt.where(Movement.product_id == product_id)
    return [(pid, d, int(i or 0), int(o or 0)) for pid, d, i, o in db.execute(stmt)]


def branch_period_sums(db: Session, start: date, end: date) -> dict[tuple[int, int], tuple[int, int]]:
    """(filial, mahsulot) -> (kirim, chiqim) davr ichida."""
    stmt = _active(
        select(Movement.branch_id, Movement.product_id, _sum_kind(KIND_IN), _sum_kind(KIND_OUT))
        .where(Movement.day >= start, Movement.day <= end)
        .group_by(Movement.branch_id, Movement.product_id),
        None,
    )
    return {(bid, pid): (int(i or 0), int(o or 0)) for bid, pid, i, o in db.execute(stmt)}


def min_future_balance(db: Session, branch_id: int, product_id: int, day: date) -> int:
    """Shu kundan boshlab keyingi barcha kunlardagi eng kichik qoldiq.

    Chiqim (yoki kirimni bekor qilish) shu miqdordan oshmasa, hech bir kunda qoldiq
    manfiy bo'lib qolmaydi — orqa sana bilan kiritilgan yozuvlarda ham.
    """
    running = balances(db, branch_id, upto=day, product_id=product_id).get(product_id, 0)
    lowest = running
    stmt = _active(
        select(Movement.day, func.sum(_signed()))
        .where(Movement.product_id == product_id, Movement.day > day)
        .group_by(Movement.day)
        .order_by(Movement.day),
        branch_id,
    )
    for _day, net in db.execute(stmt):
        running += int(net or 0)
        lowest = min(lowest, running)
    return lowest


def products_for(db: Session, product_ids) -> list[Product]:
    """Faol mahsulotlar + harakati bor nofaol mahsulotlar."""
    ids = list(product_ids)
    cond = Product.is_active.is_(True)
    if ids:
        cond = or_(cond, Product.id.in_(ids))
    return list(db.scalars(select(Product).where(cond).order_by(Product.category, Product.name)))


def month_span(start: date, end: date) -> list[tuple[int, int]]:
    months, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        months.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return months


def period_report(db: Session, branch_id: int | None, start: date, end: date) -> dict:
    """Davr hisoboti: har bir mahsulot bo'yicha boshlang'ich qoldiq, kirim, chiqim, yakuniy qoldiq."""
    opening = balances(db, branch_id, before=start)
    totals: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    by_month: dict[tuple[int, tuple[int, int]], list[int]] = defaultdict(lambda: [0, 0])
    active_days: dict[int, set] = defaultdict(set)
    for pid, d, i, o in daily_sums(db, branch_id, start, end):
        totals[pid][0] += i
        totals[pid][1] += o
        cell = by_month[(pid, (d.year, d.month))]
        cell[0] += i
        cell[1] += o
        if o:
            active_days[pid].add(d)

    months = month_span(start, end)
    days = (end - start).days + 1
    rows = []
    for p in products_for(db, set(opening) | set(totals)):
        op = opening.get(p.id, 0)
        inc, out = totals.get(p.id, (0, 0))
        if not (op or inc or out):
            continue  # bu davrda harakati ham, qoldig'i ham yo'q mahsulot hisobotni to'ldirmasin
        rows.append(
            {
                "product": p,
                "opening": op,
                "inc": inc,
                "out": out,
                "closing": op + inc - out,
                "avg_out": round(out / days) if days else 0,
                "months": [tuple(by_month.get((p.id, ym), (0, 0))) for ym in months],
            }
        )
    return {"rows": rows, "months": months, "days": days}


def product_daily(
    db: Session, branch_id: int | None, product_id: int, start: date, end: date
) -> tuple[int, list[dict]]:
    """Bitta mahsulot bo'yicha kunma-kun: kirim, chiqim, kun oxiridagi qoldiq."""
    opening = balances(db, branch_id, before=start, product_id=product_id).get(product_id, 0)
    sums = {d: (i, o) for _pid, d, i, o in daily_sums(db, branch_id, start, end, product_id)}
    rows, bal, d = [], opening, start
    while d <= end:
        inc, out = sums.get(d, (0, 0))
        bal += inc - out
        rows.append({"day": d, "inc": inc, "out": out, "closing": bal})
        d += timedelta(days=1)
    return opening, rows
