"""Superuser sozlamalari: filiallar, foydalanuvchilar, mahsulotlar, audit jurnali, zaxira nusxa.

Hech narsa o'chirilmaydi: filial, foydalanuvchi va mahsulot "nofaol" qilinadi, tarix saqlanadi.
"""
from collections import defaultdict
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..backup import BACKUP_NAME_RE, list_backups, make_backup, sqlite_path
from ..config import settings
from ..db import get_db
from ..models import ROLE_ADMIN, ROLE_SUPER, STATUS_ACTIVE, STATUS_PENDING, AuditLog, Branch, Movement, Product, User
from ..security import hash_password
from ..web import USERNAME_RE, audit, current_user, flash, fmt_qty, local_now, parse_int, parse_qty, render, super_user

router = APIRouter(prefix="/admin")

UNITS = ["kg", "g", "l", "ml", "dona", "quti", "qop", "bog'", "paket", "blok"]


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


# ---------------- Filiallar ----------------

def _branch_error(db: Session, name: str, exclude_id: int | None = None) -> str | None:
    if not name:
        return "Filial nomini kiriting."
    if len(name) > 120:
        return "Nom juda uzun."
    stmt = select(Branch.id).where(func.lower(Branch.name) == name.lower())
    if exclude_id:
        stmt = stmt.where(Branch.id != exclude_id)
    if db.scalar(stmt):
        return "Bunday nomli filial allaqachon bor."
    return None


def _branches_page(request, db, error=None, form=None, status=200):
    items = list(db.scalars(select(Branch).order_by(Branch.id)))
    admins = defaultdict(list)
    for u in db.scalars(select(User).where(User.branch_id.is_not(None)).order_by(User.username)):
        admins[u.branch_id].append(u)
    return render(request, "admin_branches.html", status_code=status, nav="branches", items=items,
                  admins=admins, error=error, form=form or {})


@router.get("/branches")
def branches(request: Request, user: User = Depends(super_user), db: Session = Depends(get_db)):
    return _branches_page(request, db)


@router.post("/branches")
def branch_create(request: Request, name: str = Form(""), address: str = Form(""),
                  user: User = Depends(super_user), db: Session = Depends(get_db)):
    name, address = name.strip(), address.strip()[:255]
    error = _branch_error(db, name)
    if error:
        return _branches_page(request, db, error, {"name": name, "address": address}, 422)
    db.add(Branch(name=name, address=address))
    audit(db, request, user, "branch_create", f"Filial qo'shildi: {name}")
    db.commit()
    flash(request, f"Filial qo'shildi: {name}")
    return _redirect("/admin/branches")


@router.get("/branches/{bid}")
def branch_edit(request: Request, bid: int, user: User = Depends(super_user), db: Session = Depends(get_db)):
    b = db.get(Branch, bid) or _not_found()
    return render(request, "admin_branch_edit.html", nav="branches", b=b, error=None)


@router.post("/branches/{bid}")
def branch_update(request: Request, bid: int, name: str = Form(""), address: str = Form(""),
                  is_active: str = Form(""), user: User = Depends(super_user), db: Session = Depends(get_db)):
    b = db.get(Branch, bid) or _not_found()
    name = name.strip()
    error = _branch_error(db, name, exclude_id=b.id)
    if error:
        return render(request, "admin_branch_edit.html", status_code=422, nav="branches", b=b, error=error)
    changes = []
    if b.name != name:
        changes.append(f"nom: {b.name} → {name}")
    if b.is_active != bool(is_active):
        changes.append("faollashtirildi" if is_active else "nofaol qilindi")
    b.name, b.address, b.is_active = name, address.strip()[:255], bool(is_active)
    audit(db, request, user, "branch_update", f"Filial #{b.id}: " + (", ".join(changes) or "tahrirlandi"))
    db.commit()
    flash(request, "Filial saqlandi.")
    return _redirect("/admin/branches")


# ---------------- Foydalanuvchilar ----------------

def _users_page(request, db, error=None, form=None, status=200):
    items = list(db.scalars(
        select(User).where(User.status != STATUS_PENDING)
        .order_by(User.role.desc(), User.branch_id, User.username)
    ))
    pending = db.scalar(select(func.count(User.id)).where(User.status == STATUS_PENDING)) or 0
    return render(request, "admin_users.html", status_code=status, nav="users", items=items, pending=pending,
                  branches=list(db.scalars(select(Branch).order_by(Branch.id))), error=error,
                  form=form or {"role": ROLE_ADMIN, "must_change": "on"})


def _role_branch_error(db: Session, role: str, branch_id: int | None) -> str | None:
    if role not in (ROLE_ADMIN, ROLE_SUPER):
        return "Rolni tanlang."
    if role == ROLE_ADMIN:
        b = db.get(Branch, branch_id) if branch_id else None
        if b is None:
            return "Filial adminiga filial biriktirilishi shart."
    return None


@router.get("/users")
def users(request: Request, user: User = Depends(super_user), db: Session = Depends(get_db)):
    return _users_page(request, db)


@router.post("/users")
def user_create(
    request: Request, username: str = Form(""), full_name: str = Form(""), password: str = Form(""),
    role: str = Form(ROLE_ADMIN), branch_id: str = Form(""), must_change: str = Form(""),
    user: User = Depends(super_user), db: Session = Depends(get_db),
):
    username, full_name = username.strip(), full_name.strip()[:120]
    bid = parse_int(branch_id)
    form = {"username": username, "full_name": full_name, "role": role, "branch_id": bid, "must_change": must_change}
    error = None
    if not USERNAME_RE.match(username):
        error = "Login 3–64 ta belgi: lotin harflari, raqamlar, nuqta, chiziqcha yoki pastki chiziq."
    elif db.scalar(select(User.id).where(func.lower(User.username) == username.lower())):
        error = "Bunday login band."
    elif len(password) < 8:
        error = "Parol kamida 8 ta belgidan iborat bo'lsin."
    else:
        error = _role_branch_error(db, role, bid)
    if error:
        return _users_page(request, db, error, form, 422)
    new = User(username=username, full_name=full_name, password_hash=hash_password(password), role=role,
               branch_id=bid if role == ROLE_ADMIN else None, must_change_password=bool(must_change))
    db.add(new)
    db.flush()
    where = new.branch.name if new.branch else "barcha filiallar"
    audit(db, request, user, "user_create", f"Foydalanuvchi yaratildi: {username} ({role}, {where})")
    db.commit()
    flash(request, f"Foydalanuvchi yaratildi: {username}. Login va parolni unga bering.")
    return _redirect("/admin/users")


@router.get("/users/{uid}")
def user_edit(request: Request, uid: int, user: User = Depends(super_user), db: Session = Depends(get_db)):
    target = db.get(User, uid) or _not_found()
    return _user_edit_page(request, db, target)


def _user_has_movements(db: Session, uid: int) -> bool:
    return bool(db.scalar(
        select(func.count(Movement.id)).where(or_(Movement.created_by == uid, Movement.cancelled_by == uid))
    ))


def _user_edit_page(request, db, target, error=None, status=200):
    return render(request, "admin_user_edit.html", status_code=status, nav="users", u=target, error=error,
                  branches=list(db.scalars(select(Branch).order_by(Branch.id))),
                  can_delete=not _user_has_movements(db, target.id))


@router.post("/users/{uid}")
def user_update(
    request: Request, uid: int, full_name: str = Form(""), role: str = Form(ROLE_ADMIN),
    branch_id: str = Form(""), is_active: str = Form(""),
    user: User = Depends(super_user), db: Session = Depends(get_db),
):
    target = db.get(User, uid) or _not_found()
    bid = parse_int(branch_id)
    active = bool(is_active)
    error = _role_branch_error(db, role, bid)
    if not error and target.id == user.id and (role != ROLE_SUPER or not active):
        error = "O'zingizni bloklay yoki superuser rolidan chiqara olmaysiz."
    if not error and target.is_super and (role != ROLE_SUPER or not active):
        others = db.scalar(select(func.count(User.id)).where(
            User.role == ROLE_SUPER, User.is_active.is_(True), User.id != target.id)) or 0
        if not others:
            error = "Kamida bitta faol superuser qolishi kerak."
    if error:
        return _user_edit_page(request, db, target, error, 422)
    target.full_name = full_name.strip()[:120]
    target.role = role
    target.branch_id = bid if role == ROLE_ADMIN else None
    target.is_active = active
    db.flush()
    db.refresh(target)
    where = target.branch.name if target.branch else "barcha filiallar"
    audit(db, request, user, "user_update",
          f"{target.username}: {role}, {where}, {'faol' if active else 'bloklangan'}")
    db.commit()
    flash(request, f"Saqlandi: {target.username}")
    return _redirect("/admin/users")


@router.get("/requests")
def requests_page(request: Request, user: User = Depends(super_user), db: Session = Depends(get_db)):
    items = list(db.scalars(
        select(User).where(User.status == STATUS_PENDING).order_by(User.created_at)
    ))
    return render(request, "admin_requests.html", nav="requests", items=items)


@router.post("/requests/{uid}/approve")
def request_approve(request: Request, uid: int, user: User = Depends(super_user), db: Session = Depends(get_db)):
    target = db.get(User, uid) or _not_found()
    if target.status != STATUS_PENDING:
        return _redirect("/admin/requests")
    target.status = STATUS_ACTIVE
    audit(db, request, user, "request_approve",
          f"So'rov tasdiqlandi: {target.username} ({target.branch.name if target.branch else '—'})")
    db.commit()
    flash(request, f"{target.username} tasdiqlandi. Endi tizimga kira oladi.")
    return _redirect("/admin/requests")


@router.post("/requests/{uid}/reject")
def request_reject(request: Request, uid: int, user: User = Depends(super_user), db: Session = Depends(get_db)):
    target = db.get(User, uid) or _not_found()
    if target.status != STATUS_PENDING:
        return _redirect("/admin/requests")
    audit(db, request, user, "request_reject",
          f"So'rov rad etildi: {target.username} ({target.branch.name if target.branch else '—'})")
    db.delete(target)
    db.commit()
    flash(request, f"{target.username} so'rovi rad etildi.")
    return _redirect("/admin/requests")


@router.post("/users/{uid}/delete")
def user_delete(request: Request, uid: int, user: User = Depends(super_user), db: Session = Depends(get_db)):
    target = db.get(User, uid) or _not_found()
    if target.id == user.id:
        return _user_edit_page(request, db, target, "O'zingizni o'chira olmaysiz.", 422)
    if _user_has_movements(db, target.id):
        return _user_edit_page(
            request, db, target,
            "Bu foydalanuvchi yozuv kiritgan, shuning uchun uni o'chirib bo'lmaydi. Buning o'rniga bloklang.", 422,
        )
    if target.is_super:
        others = db.scalar(select(func.count(User.id)).where(
            User.role == ROLE_SUPER, User.is_active.is_(True), User.id != target.id)) or 0
        if not others:
            return _user_edit_page(request, db, target, "Kamida bitta faol superuser qolishi kerak.", 422)
    username = target.username
    db.query(AuditLog).filter(AuditLog.user_id == target.id).update({"user_id": None})
    db.delete(target)
    audit(db, request, user, "user_delete", f"Foydalanuvchi butunlay o'chirildi: {username}")
    db.commit()
    flash(request, f"{username} butunlay o'chirildi.")
    return _redirect("/admin/users")


@router.post("/users/{uid}/password")
def user_password(
    request: Request, uid: int, password: str = Form(""), must_change: str = Form(""),
    user: User = Depends(super_user), db: Session = Depends(get_db),
):
    target = db.get(User, uid) or _not_found()
    if len(password) < 8:
        return _user_edit_page(request, db, target, "Parol kamida 8 ta belgidan iborat bo'lsin.", 422)
    target.password_hash = hash_password(password)
    target.must_change_password = bool(must_change)
    audit(db, request, user, "user_password", f"{target.username} paroli yangilandi")
    db.commit()
    flash(request, f"{target.username} uchun yangi parol o'rnatildi. Uning eski sessiyalari yopildi.")
    return _redirect(f"/admin/users/{target.id}")


# ---------------- Mahsulotlar ----------------

def _product_form(db: Session, name: str, unit: str, category: str, min_qty: str, exclude_id: int | None = None):
    name, unit, category = name.strip(), unit.strip()[:20], category.strip()[:60]
    form = {"name": name, "unit": unit, "category": category, "min_qty": min_qty}
    if not name or len(name) > 120:
        return form, None, "Mahsulot nomini kiriting (120 belgigacha)."
    if not unit:
        return form, None, "O'lchov birligini tanlang."
    stmt = select(Product.id).where(func.lower(Product.name) == name.lower())
    if exclude_id:
        stmt = stmt.where(Product.id != exclude_id)
    if db.scalar(stmt):
        return form, None, "Bunday nomli mahsulot allaqachon bor."
    try:
        min_milli = parse_qty(min_qty) or 0
    except ValueError as exc:
        return form, None, f"Minimal qoldiq: {exc}"
    return form, min_milli, None


def _products_page(request, db, q="", error=None, form=None, status=200):
    stmt = select(Product).order_by(Product.is_active.desc(), Product.category, Product.name)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(Product.name).like(like), func.lower(Product.category).like(like)))
    categories = sorted({c for c in db.scalars(select(Product.category)) if c})
    return render(request, "admin_products.html", status_code=status, nav="products",
                  items=list(db.scalars(stmt)), q=q, units=UNITS, categories=categories,
                  error=error, form=form or {"unit": "kg"})


@router.get("/products")
def products(request: Request, q: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _products_page(request, db, q.strip())


@router.post("/products")
def product_create(
    request: Request, name: str = Form(""), unit: str = Form("kg"), category: str = Form(""),
    min_qty: str = Form(""), user: User = Depends(current_user), db: Session = Depends(get_db),
):
    form, min_milli, error = _product_form(db, name, unit, category, min_qty)
    if error:
        return _products_page(request, db, error=error, form=form, status=422)
    db.add(Product(name=form["name"], unit=form["unit"], category=form["category"], min_milli=min_milli))
    audit(db, request, user, "product_create", f"Mahsulot qo'shildi: {form['name']} ({form['unit']})")
    db.commit()
    flash(request, f"Mahsulot qo'shildi: {form['name']}")
    return _redirect("/admin/products")


@router.get("/products/{pid}")
def product_edit(request: Request, pid: int, user: User = Depends(super_user), db: Session = Depends(get_db)):
    p = db.get(Product, pid) or _not_found()
    return _product_edit_page(request, db, p)


def _product_edit_page(request, db, p, error=None, status=200):
    categories = sorted({c for c in db.scalars(select(Product.category)) if c})
    return render(request, "admin_product_edit.html", status_code=status, nav="products", p=p, units=UNITS,
                  categories=categories, error=error)


@router.post("/products/{pid}")
def product_update(
    request: Request, pid: int, name: str = Form(""), unit: str = Form("kg"), category: str = Form(""),
    min_qty: str = Form(""), is_active: str = Form(""),
    user: User = Depends(super_user), db: Session = Depends(get_db),
):
    p = db.get(Product, pid) or _not_found()
    form, min_milli, error = _product_form(db, name, unit, category, min_qty, exclude_id=p.id)
    if error:
        return _product_edit_page(request, db, p, error, 422)
    old = f"{p.name} ({p.unit})"
    p.name, p.unit, p.category, p.min_milli, p.is_active = (
        form["name"], form["unit"], form["category"], min_milli, bool(is_active))
    audit(db, request, user, "product_update",
          f"{old} → {p.name} ({p.unit}), min {fmt_qty(min_milli)}, {'faol' if p.is_active else 'nofaol'}")
    db.commit()
    flash(request, f"Mahsulot saqlandi: {p.name}")
    return _redirect("/admin/products")


# ---------------- Audit jurnali ----------------

@router.get("/audit")
def audit_log(request: Request, page: str = "1", action: str = "",
              user: User = Depends(super_user), db: Session = Depends(get_db)):
    size = 100
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pages = max(1, -(-total // size))
    pg = min(max(parse_int(page) or 1, 1), pages)
    items = list(db.scalars(stmt.order_by(AuditLog.id.desc()).offset((pg - 1) * size).limit(size)))
    actions = sorted(db.scalars(select(AuditLog.action).distinct()))
    return render(request, "admin_audit.html", nav="audit", items=items, page=pg, pages=pages, total=total,
                  action=action, actions=actions, qs=urlencode({"action": action}))


# ---------------- Zaxira nusxa ----------------

@router.get("/backup")
def backup_page(request: Request, user: User = Depends(super_user)):
    return render(request, "admin_backup.html", nav="backup", items=list_backups(),
                  is_sqlite=sqlite_path() is not None, keep_days=settings.backup_keep_days,
                  folder=str(settings.backup_dir))


@router.post("/backup/run")
def backup_run(request: Request, user: User = Depends(super_user), db: Session = Depends(get_db)):
    if sqlite_path() is None:
        raise HTTPException(status_code=400, detail="Zaxira nusxa faqat SQLite bazasi uchun ishlaydi.")
    dest = make_backup(settings.backup_dir / f"restaran-{local_now():%Y-%m-%d-%H%M%S}.db")
    audit(db, request, user, "backup", f"Zaxira nusxa yaratildi: {dest.name}")
    db.commit()
    flash(request, f"Zaxira nusxa yaratildi: {dest.name}")
    return _redirect("/admin/backup")


@router.get("/backup/file/{name}")
def backup_file(name: str, user: User = Depends(super_user)):
    if not BACKUP_NAME_RE.match(name):
        _not_found()
    path = settings.backup_dir / name
    if not path.is_file():
        _not_found()
    return FileResponse(path, filename=name, media_type="application/octet-stream")


def _not_found():
    raise HTTPException(status_code=404)
