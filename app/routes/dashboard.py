"""Bosh sahifa: filial qoldig'i yoki (superuser uchun) barcha filiallar."""
from collections import defaultdict

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Branch, Movement, Product, User
from ..services import balances, branch_product_balances, daily_sums
from ..web import active_branches, current_user, flash, render, resolve_branch, today

router = APIRouter()


@router.get("/")
def home(request: Request, branch: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.is_super and not branch:
        return _all_branches(request, db)
    b = resolve_branch(db, user, branch, allow_all=False)
    if b is None:
        flash(request, "Avval kamida bitta filial yarating.", "info")
        return RedirectResponse("/admin/branches", status_code=303)
    return _one_branch(request, db, user, b)


def _one_branch(request: Request, db: Session, user: User, b: Branch):
    t = today()
    bal = balances(db, b.id)
    todays = {pid: (i, o) for pid, _d, i, o in daily_sums(db, b.id, t, t)}
    rows = []
    for p in db.scalars(select(Product).order_by(Product.category, Product.name)):
        qty = bal.get(p.id, 0)
        if not p.is_active and not qty:
            continue
        tin, tout = todays.get(p.id, (0, 0))
        rows.append({"p": p, "bal": qty, "tin": tin, "tout": tout,
                     "low": p.min_milli > 0 and qty <= p.min_milli})
    recent = list(db.scalars(
        select(Movement).where(Movement.branch_id == b.id).order_by(Movement.id.desc()).limit(8)
    ))
    today_count = db.scalar(
        select(func.count(Movement.id)).where(
            Movement.branch_id == b.id, Movement.day == t, Movement.cancelled_at.is_(None)
        )
    ) or 0
    return render(
        request, "dashboard_branch.html", nav="home", branch=b, rows=rows, recent=recent,
        branches=active_branches(db) if user.is_super else [],
        in_stock=sum(1 for r in rows if r["bal"] > 0), low=sum(1 for r in rows if r["low"]),
        today_count=today_count,
    )


def _all_branches(request: Request, db: Session):
    t = today()
    branches = active_branches(db)
    bp = branch_product_balances(db)
    rows = []
    for p in db.scalars(select(Product).order_by(Product.category, Product.name)):
        cells = [bp.get((b.id, p.id), 0) for b in branches]
        if not p.is_active and not any(cells):
            continue
        rows.append({"p": p, "cells": cells, "total": sum(cells),
                     "low": [p.min_milli > 0 and c <= p.min_milli for c in cells]})

    counts = defaultdict(lambda: {"in": 0, "out": 0})
    for bid, kind, n in db.execute(
        select(Movement.branch_id, Movement.kind, func.count(Movement.id))
        .where(Movement.day == t, Movement.cancelled_at.is_(None))
        .group_by(Movement.branch_id, Movement.kind)
    ):
        counts[bid][kind] = n
    last = dict(db.execute(select(Movement.branch_id, func.max(Movement.created_at)).group_by(Movement.branch_id)).all())
    cards = []
    for i, b in enumerate(branches):
        cards.append({"b": b, "in": counts[b.id]["in"], "out": counts[b.id]["out"], "last": last.get(b.id),
                      "low": sum(1 for r in rows if r["low"][i])})
    return render(request, "dashboard_super.html", nav="home", branches=branches, rows=rows, cards=cards)
