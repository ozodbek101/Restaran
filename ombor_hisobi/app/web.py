"""Sahifalar uchun umumiy yordamchilar: shablonlar, kirish tekshiruvi, formatlash."""
import hmac
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import AuditLog, Branch, STATUS_PENDING, User
from .security import password_signature

TZ = ZoneInfo(settings.timezone)
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")

MONTHS = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul",
          "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"]
WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
KIND_LABELS = {"in": "Kirim", "out": "Chiqim"}
CSRF_MESSAGE = "Sahifa eskirgan. Sahifani yangilang va qaytadan urinib ko'ring."


class LoginRequired(Exception):
    pass


class PasswordChangeRequired(Exception):
    pass


# ---------- vaqt va formatlash ----------

def today() -> date:
    return datetime.now(TZ).date()


def local_now() -> datetime:
    return datetime.now(TZ)


def fmt_qty(milli) -> str:
    """2500 -> '2,5'; 1250000 -> '1 250'."""
    if milli is None:
        return ""
    milli = int(milli)
    sign = "−" if milli < 0 else ""
    whole, frac = divmod(abs(milli), 1000)
    text = f"{whole:,}".replace(",", " ")
    if frac:
        text += "," + f"{frac:03d}".rstrip("0")
    return sign + text


def qty_input(milli) -> str:
    """Forma maydoni uchun: 2500 -> '2,5' (bo'shliqsiz)."""
    if milli is None:
        return ""
    whole, frac = divmod(int(milli), 1000)
    return str(whole) + ("," + f"{frac:03d}".rstrip("0") if frac else "")


def fmt_date(d) -> str:
    return d.strftime("%d.%m.%Y") if d else ""


def fmt_dt(dt) -> str:
    if not dt:
        return ""
    return dt.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%d.%m.%Y %H:%M")


def weekday(d) -> str:
    return WEEKDAYS[d.weekday()] if d else ""


def month_name(y: int, m: int) -> str:
    return f"{MONTHS[m - 1]} {y}"


def parse_qty(raw) -> int | None:
    """'2,5' / '2.5' / '1 250' -> milli. Bo'sh -> None. Xato bo'lsa ValueError (o'zbekcha matn bilan)."""
    text = str(raw or "").strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("Son noto'g'ri yozilgan") from None
    if not value.is_finite():
        raise ValueError("Son noto'g'ri yozilgan")
    if value < 0:
        raise ValueError("Manfiy son kiritib bo'lmaydi")
    milli = value * 1000
    if milli != milli.to_integral_value():
        raise ValueError("Verguldan keyin ko'pi bilan 3 ta raqam")
    if milli > 10**12:
        raise ValueError("Juda katta son")
    return int(milli)


def parse_date(raw, default: date | None = None) -> date | None:
    try:
        return date.fromisoformat(str(raw).strip())
    except (TypeError, ValueError):
        return default


def parse_int(raw) -> int | None:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return None


def last_day_of_month(y: int, m: int) -> date:
    return (date(y + m // 12, m % 12 + 1, 1)) - timedelta(days=1)


# ---------- shablonlar ----------

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters.update(qty=fmt_qty, qin=qty_input, d=fmt_date, dt=fmt_dt, wd=weekday)
templates.env.globals.update(month_name=month_name, settings=settings, KIND_LABELS=KIND_LABELS)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session.setdefault("_flash", []).append([kind, message])


def csrf_token(request: Request) -> str:
    token = request.session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["_csrf"] = token
    return token


def render(request: Request, name: str, status_code: int = 200, **context):
    context.setdefault("user", getattr(request.state, "user", None))
    context.setdefault("pending_requests", getattr(request.state, "pending_requests", 0))
    context.setdefault("nav", "")
    context["flashes"] = request.session.pop("_flash", [])
    context["csrf"] = csrf_token(request)
    context["today"] = today()
    return templates.TemplateResponse(request, name, context, status_code=status_code)


async def csrf_protect(request: Request) -> None:
    """Har bir POST so'rovida yashirin csrf_token tekshiriladi (boshqa saytdan soxta so'rovlarga qarshi)."""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    sent = request.headers.get("x-csrf-token", "")
    if not sent and "form" in request.headers.get("content-type", ""):
        form = await request.form()
        sent = str(form.get("csrf_token") or "")
    expected = request.session.get("_csrf", "")
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        raise HTTPException(status_code=400, detail=CSRF_MESSAGE)


# ---------- foydalanuvchi va huquqlar ----------

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = request.session.get("uid")
    user = db.get(User, uid) if isinstance(uid, int) else None
    valid = (
        user is not None
        and user.is_active
        and request.session.get("sig") == password_signature(user.password_hash)
        and (user.is_super or (user.branch is not None and user.branch.is_active))
    )
    if not valid:
        request.session.pop("uid", None)
        request.session.pop("sig", None)
        raise LoginRequired()
    request.state.user = user
    if user.is_super:
        request.state.pending_requests = db.scalar(
            select(func.count(User.id)).where(User.status == STATUS_PENDING)
        ) or 0
    if user.must_change_password and request.url.path not in ("/account/password", "/logout"):
        raise PasswordChangeRequired()
    return user


def super_user(user: User = Depends(current_user)) -> User:
    if not user.is_super:
        raise HTTPException(status_code=403)
    return user


def active_branches(db: Session) -> list[Branch]:
    return list(db.scalars(select(Branch).where(Branch.is_active.is_(True)).order_by(Branch.id)))


def resolve_branch(db: Session, user: User, requested, allow_all: bool) -> Branch | None:
    """Filial admini doim faqat o'z filialini oladi (so'rovdagi boshqa filial e'tiborga olinmaydi).

    Superuser: tanlangan filial; tanlanmagan bo'lsa allow_all=True da None (barcha filiallar),
    aks holda birinchi faol filial.
    """
    if not user.is_super:
        return user.branch
    bid = parse_int(requested)
    if bid:
        branch = db.get(Branch, bid)
        if branch is not None:
            return branch
    if allow_all:
        return None
    branches = active_branches(db)
    return branches[0] if branches else None


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def audit(db: Session, request: Request, user: User | None, action: str, details: str = "") -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            details=details[:2000],
            ip=client_ip(request),
        )
    )
