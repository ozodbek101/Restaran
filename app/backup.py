"""Bazaning zaxira nusxalari (faqat SQLite uchun; PostgreSQL uchun pg_dump ishlating)."""
import asyncio
import logging
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.engine import make_url

from .config import settings

log = logging.getLogger("ombor.backup")
BACKUP_NAME_RE = re.compile(r"^restaran-(\d{4}-\d{2}-\d{2})(?:-\d{6})?\.db$")


def sqlite_path() -> Path | None:
    if not settings.is_sqlite:
        return None
    database = make_url(settings.database_url).database
    return Path(database).resolve() if database else None


def make_backup(dest: Path) -> Path:
    """Ishlab turgan bazadan xavfsiz nusxa oladi (SQLite backup API, yozuvlar to'xtamaydi)."""
    src_path = sqlite_path()
    if src_path is None:
        raise RuntimeError("Zaxira nusxa faqat SQLite bazasi uchun ishlaydi")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    src = sqlite3.connect(str(src_path), timeout=30)
    try:
        dst = sqlite3.connect(str(tmp))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    tmp.replace(dest)
    return dest


def list_backups() -> list[dict]:
    folder = settings.backup_dir
    if not folder.exists():
        return []
    items = []
    for path in folder.iterdir():
        if path.is_file() and BACKUP_NAME_RE.match(path.name):
            items.append({"name": path.name, "size": path.stat().st_size, "mtime": path.stat().st_mtime})
    return sorted(items, key=lambda x: x["mtime"], reverse=True)


def prune_backups(today: date) -> None:
    limit = today - timedelta(days=max(settings.backup_keep_days, 1))
    for item in list_backups():
        match = BACKUP_NAME_RE.match(item["name"])
        try:
            made = date.fromisoformat(match.group(1))
        except (AttributeError, ValueError):
            continue
        if made < limit:
            (settings.backup_dir / item["name"]).unlink(missing_ok=True)


def daily_backup(today: date) -> Path | None:
    if sqlite_path() is None:
        return None
    dest = settings.backup_dir / f"restaran-{today.isoformat()}.db"
    if not dest.exists():
        make_backup(dest)
        log.info("Kunlik zaxira nusxa yaratildi: %s", dest)
    prune_backups(today)
    return dest


async def backup_loop() -> None:
    """Har soatda tekshiradi: bugungi zaxira nusxa bo'lmasa, yaratadi."""
    from .web import today

    while True:
        try:
            await asyncio.to_thread(daily_backup, today())
        except Exception:  # noqa: BLE001 — zaxira xatosi ilovani to'xtatmasin
            log.exception("Zaxira nusxa yaratishda xato")
        await asyncio.sleep(3600)
