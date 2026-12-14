"""Jadval modellari.

Miqdorlar butun son ko'rinishida, mingdan bir ulushda saqlanadi (qty_milli):
2,5 kg -> 2500. Shunda yig'indilar hech qachon yaxlitlash xatosiga uchramaydi.
Harakatlar (kirim/chiqim) hech qachon o'chirilmaydi: xato yozuv "bekor qilinadi".
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ROLE_SUPER = "superuser"
ROLE_ADMIN = "admin"
KIND_IN = "in"
KIND_OUT = "out"
STATUS_ACTIVE = "active"
STATUS_PENDING = "pending"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    address: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=ROLE_ADMIN)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default=STATUS_ACTIVE)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    branch: Mapped[Branch | None] = relationship(lazy="joined")

    @property
    def is_super(self) -> bool:
        return self.role == ROLE_SUPER

    @property
    def is_pending(self) -> bool:
        return self.status == STATUS_PENDING

    @property
    def display_name(self) -> str:
        return self.full_name or self.username


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    unit: Mapped[str] = mapped_column(String(20), default="kg")
    category: Mapped[str] = mapped_column(String(60), default="")
    # Shu miqdordan kam qolsa "kam qoldi" deb ko'rsatiladi (0 = tekshirilmaydi).
    min_milli: Mapped[int] = mapped_column(BigInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Movement(Base):
    """Bitta kirim yoki chiqim yozuvi."""

    __tablename__ = "movements"
    __table_args__ = (
        Index("ix_mov_branch_product_day", "branch_id", "product_id", "day"),
        Index("ix_mov_branch_day", "branch_id", "day"),
        CheckConstraint("qty_milli > 0", name="ck_mov_qty_positive"),
        CheckConstraint("kind in ('in', 'out')", name="ck_mov_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    kind: Mapped[str] = mapped_column(String(3))
    qty_milli: Mapped[int] = mapped_column(BigInteger)
    day: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(255), default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(255), default="")

    branch: Mapped[Branch] = relationship(lazy="joined")
    product: Mapped[Product] = relationship(lazy="joined")
    creator: Mapped[User] = relationship(foreign_keys=[created_by], lazy="joined")
    canceller: Mapped[User | None] = relationship(foreign_keys=[cancelled_by], lazy="joined")


class AuditLog(Base):
    """Kim, qachon, nima qilgani (kirish, yozuv, bekor qilish, sozlamalar)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    details: Mapped[str] = mapped_column(Text, default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    user: Mapped[User | None] = relationship(lazy="joined")
