"""Kirish, chiqish, ro'yxatdan o'tish so'rovi, parolni almashtirish."""
import threading
import time

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ROLE_ADMIN, STATUS_PENDING, Branch, User, utcnow
from ..security import DUMMY_HASH, hash_password, password_signature, verify_password
from ..web import USERNAME_RE, active_branches, audit, client_ip, current_user, flash, parse_int, render

router = APIRouter()

# Parolni taxmin qilishga qarshi: 15 daqiqada 5 ta xato -> 5 daqiqa kutish.
MAX_FAILS, WINDOW, LOCK_SECONDS = 5, 900, 300
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()


def _throttle_key(request: Request, username: str) -> str:
    return f"{client_ip(request)}|{username.lower()}"


def _seconds_locked(key: str) -> int:
    now = time.monotonic()
    with _lock:
        attempts = [t for t in _fails.get(key, []) if now - t < WINDOW]
        _fails[key] = attempts
        if len(attempts) >= MAX_FAILS:
            remaining = LOCK_SECONDS - (now - attempts[-1])
            if remaining > 0:
                return int(remaining) + 1
            _fails[key] = []
    return 0


def _record_fail(key: str) -> None:
    with _lock:
        _fails.setdefault(key, []).append(time.monotonic())


def _safe_next(target: str) -> str:
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return "/"


@router.get("/login")
def login_page(request: Request, next: str = "/"):
    if request.session.get("uid"):
        return RedirectResponse("/", status_code=303)
    return render(request, "login.html", next=_safe_next(next), username="", error=None)


@router.post("/login")
def login(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next: str = Form("/"),
    db: Session = Depends(get_db),
):
    username = username.strip()
    key = _throttle_key(request, username)

    def fail(message: str, status: int = 401):
        return render(request, "login.html", status_code=status, error=message,
                      username=username, next=_safe_next(next))

    wait = _seconds_locked(key)
    if wait:
        return fail(f"Juda ko'p xato urinish. {wait // 60 + 1} daqiqadan keyin qayta urinib ko'ring.", 429)

    user = db.scalar(select(User).where(func.lower(User.username) == username.lower())) if username else None
    if user is None:
        verify_password(password, DUMMY_HASH)  # javob vaqti bir xil bo'lishi uchun
        _record_fail(key)
        return fail("Login yoki parol noto'g'ri.")
    if not verify_password(password, user.password_hash):
        _record_fail(key)
        audit(db, request, user, "login_failed", "Noto'g'ri parol")
        db.commit()
        return fail("Login yoki parol noto'g'ri.")
    if user.is_pending:
        return fail("So'rovingiz hali tasdiqlanmagan. Superadmin tasdig'ini kuting.", 403)
    if not user.is_active:
        return fail("Bu foydalanuvchi bloklangan. Superadminga murojaat qiling.", 403)
    if not user.is_super and (user.branch is None or not user.branch.is_active):
        return fail("Filialingiz faol emas yoki biriktirilmagan. Superadminga murojaat qiling.", 403)

    with _lock:
        _fails.pop(key, None)
    request.session.clear()
    request.session["uid"] = user.id
    request.session["sig"] = password_signature(user.password_hash)
    user.last_login_at = utcnow()
    audit(db, request, user, "login", "Tizimga kirdi")
    db.commit()
    return RedirectResponse(_safe_next(next), status_code=303)


@router.get("/register")
def register_page(request: Request, db: Session = Depends(get_db)):
    if request.session.get("uid"):
        return RedirectResponse("/", status_code=303)
    return render(request, "register.html", branches=active_branches(db), form={}, error=None)


@router.post("/register")
def register(
    request: Request,
    full_name: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    confirm: str = Form(""),
    branch_id: str = Form(""),
    db: Session = Depends(get_db),
):
    full_name, username = full_name.strip()[:120], username.strip()
    bid = parse_int(branch_id)
    form = {"full_name": full_name, "username": username, "branch_id": bid}

    def fail(message: str, status: int = 422):
        return render(request, "register.html", status_code=status, branches=active_branches(db),
                      form=form, error=message)

    branch = db.get(Branch, bid) if bid else None
    if not full_name:
        return fail("Ism familiyangizni kiriting.")
    if not USERNAME_RE.match(username):
        return fail("Login 3–64 ta belgi: lotin harflari, raqamlar, nuqta, chiziqcha yoki pastki chiziq.")
    if db.scalar(select(User.id).where(func.lower(User.username) == username.lower())):
        return fail("Bunday login band.")
    if len(password) < 8:
        return fail("Parol kamida 8 ta belgidan iborat bo'lsin.")
    if password != confirm:
        return fail("Parollar bir xil emas.")
    if branch is None or not branch.is_active:
        return fail("Filialni tanlang.")

    new = User(username=username, full_name=full_name, password_hash=hash_password(password),
               role=ROLE_ADMIN, branch_id=branch.id, status=STATUS_PENDING)
    db.add(new)
    db.flush()
    audit(db, request, None, "register_request", f"So'rov yuborildi: {username} ({branch.name})")
    db.commit()
    flash(request, "So'rovingiz yuborildi. Superadmin tasdiqlagach tizimga kira olasiz.")
    return RedirectResponse("/login", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.get("/account/password")
def password_page(request: Request, user: User = Depends(current_user)):
    return render(request, "password.html", nav="password", error=None)


@router.post("/account/password")
def password_change(
    request: Request,
    current: str = Form(""),
    new: str = Form(""),
    confirm: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    error = None
    if not verify_password(current, user.password_hash):
        error = "Joriy parol noto'g'ri."
    elif len(new) < 8:
        error = "Yangi parol kamida 8 ta belgidan iborat bo'lsin."
    elif new != confirm:
        error = "Yangi parollar bir xil emas."
    elif new == current:
        error = "Yangi parol eskisidan farq qilsin."
    if error:
        return render(request, "password.html", status_code=422, nav="password", error=error)

    user.password_hash = hash_password(new)
    user.must_change_password = False
    request.session["sig"] = password_signature(user.password_hash)
    audit(db, request, user, "password", "Parolini o'zgartirdi")
    db.commit()
    flash(request, "Parol o'zgartirildi.")
    return RedirectResponse("/", status_code=303)
