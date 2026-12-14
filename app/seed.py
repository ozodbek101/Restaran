"""Birinchi ishga tushirishda jadvallar, filiallar, superuser va namunaviy mahsulotlar."""
import logging

from sqlalchemy import func, inspect, select, text

from .config import settings
from .db import Base, SessionLocal, engine
from .models import ROLE_SUPER, STATUS_ACTIVE, Branch, Product, User
from .security import hash_password

log = logging.getLogger("ombor.seed")

DEFAULT_PRODUCTS = [
    ("Kartoshka", "kg", "Sabzavotlar"),
    ("Sabzi", "kg", "Sabzavotlar"),
    ("Piyoz", "kg", "Sabzavotlar"),
    ("Pomidor", "kg", "Sabzavotlar"),
    ("Bodring", "kg", "Sabzavotlar"),
    ("Karam", "kg", "Sabzavotlar"),
    ("Bulg'or qalampiri", "kg", "Sabzavotlar"),
    ("Sarimsoq", "kg", "Sabzavotlar"),
    ("Ko'katlar", "bog'", "Sabzavotlar"),
    ("Mol go'shti", "kg", "Go'sht"),
    ("Qo'y go'shti", "kg", "Go'sht"),
    ("Tovuq go'shti", "kg", "Go'sht"),
    ("Guruch", "kg", "Bakaleya"),
    ("Un", "kg", "Bakaleya"),
    ("O'simlik yog'i", "l", "Bakaleya"),
    ("Shakar", "kg", "Bakaleya"),
    ("Tuz", "kg", "Bakaleya"),
    ("Tuxum", "dona", "Boshqa"),
    ("Sut", "l", "Boshqa"),
    ("Non", "dona", "Boshqa"),
]


def _migrate() -> None:
    """Eski bazaga yangi ustunlarni qo'shadi (jadval allaqachon bor bo'lsa, create_all yetmaydi)."""
    insp = inspect(engine)
    if "users" not in insp.get_table_names():
        return
    columns = {c["name"] for c in insp.get_columns("users")}
    if "status" not in columns:
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE users ADD COLUMN status VARCHAR(20) DEFAULT '{STATUS_ACTIVE}'"))
            conn.execute(text(f"UPDATE users SET status = '{STATUS_ACTIVE}' WHERE status IS NULL"))
        log.info("users jadvaliga 'status' ustuni qo'shildi")


def init_db() -> None:
    Base.metadata.create_all(engine)
    _migrate()
    with SessionLocal() as db:
        if not db.scalar(select(func.count(Branch.id))):
            for i in range(1, settings.initial_branches + 1):
                db.add(Branch(name=f"{i}-filial"))
            log.info("%s ta filial yaratildi", settings.initial_branches)

        if settings.seed_products and not db.scalar(select(func.count(Product.id))):
            for name, unit, category in DEFAULT_PRODUCTS:
                db.add(Product(name=name, unit=unit, category=category))

        has_super = db.scalar(select(func.count(User.id)).where(User.role == ROLE_SUPER))
        if not has_super:
            db.add(
                User(
                    username=settings.superuser_username,
                    full_name="Bosh administrator",
                    password_hash=hash_password(settings.superuser_password),
                    role=ROLE_SUPER,
                    must_change_password=True,
                )
            )
            log.warning(
                "Superuser yaratildi: login=%s. Birinchi kirishda parolni almashtirish so'raladi.",
                settings.superuser_username,
            )
        db.commit()
