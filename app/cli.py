"""Buyruq qatori vositalari.

  python -m app.cli create-superuser LOGIN      # yangi superuser
  python -m app.cli reset-password LOGIN        # parolni tiklash (masalan, superuser parolini unutganda)
  python -m app.cli backup                      # hozir zaxira nusxa olish
"""
import argparse
import getpass
import sys

from sqlalchemy import func, select

from .backup import make_backup
from .config import settings
from .db import SessionLocal
from .models import ROLE_SUPER, User
from .security import hash_password
from .seed import init_db


def _ask_password() -> str:
    while True:
        first = getpass.getpass("Yangi parol (kamida 8 belgi): ")
        if len(first) < 8:
            print("Parol juda qisqa.")
            continue
        if first != getpass.getpass("Parolni takrorlang: "):
            print("Parollar mos kelmadi.")
            continue
        return first


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_create = sub.add_parser("create-superuser", help="Yangi superuser yaratish")
    p_create.add_argument("username")
    p_reset = sub.add_parser("reset-password", help="Foydalanuvchi parolini tiklash")
    p_reset.add_argument("username")
    sub.add_parser("backup", help="Hozir zaxira nusxa olish")
    args = parser.parse_args(argv)

    init_db()
    if args.cmd == "backup":
        from .web import local_now

        dest = settings.backup_dir / f"restaran-{local_now():%Y-%m-%d-%H%M%S}.db"
        print("Saqlandi:", make_backup(dest))
        return 0

    with SessionLocal() as db:
        user = db.scalar(select(User).where(func.lower(User.username) == args.username.lower()))
        if args.cmd == "create-superuser":
            if user:
                print("Bunday login mavjud. Parolni tiklash uchun: reset-password", args.username)
                return 1
            user = User(username=args.username, full_name="Superadmin", role=ROLE_SUPER,
                        password_hash=hash_password(_ask_password()))
            db.add(user)
        else:
            if not user:
                print("Foydalanuvchi topilmadi:", args.username)
                return 1
            user.password_hash = hash_password(_ask_password())
            user.is_active = True
            user.must_change_password = False
        db.commit()
        print("Tayyor.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
