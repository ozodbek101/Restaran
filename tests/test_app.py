"""To'liq ssenariy testlari:  python -m pytest -q"""
import io
import os
import re
import tempfile
from datetime import timedelta

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="ombor_test_")
os.environ["AUTO_BACKUP"] = "0"
os.environ["SUPERUSER_USERNAME"] = "boss"
os.environ["SUPERUSER_PASSWORD"] = "boss-temp-1"
os.environ.pop("DATABASE_URL", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Movement, Product  # noqa: E402
from app.services import balances, period_report  # noqa: E402
from app.web import parse_qty, today  # noqa: E402

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def csrf(client, url="/login"):
    page = client.get(url)
    match = CSRF_RE.search(page.text)
    assert match, f"CSRF token not found on {url}"
    return match.group(1)


def login(client, username, password):
    token = csrf(client)
    return client.post("/login", data={"username": username, "password": password, "csrf_token": token},
                       follow_redirects=False)


def post(client, url, data, page=None):
    data = dict(data, csrf_token=csrf(client, page or "/"))
    return client.post(url, data=data, follow_redirects=False)


def pid(name):
    with SessionLocal() as db:
        return db.scalar(select(Product.id).where(Product.name == name))


def bal(branch_id, name):
    with SessionLocal() as db:
        return balances(db, branch_id).get(pid(name), 0)


@pytest.fixture(scope="module")
def boss():
    with TestClient(app) as client:
        r = login(client, "boss", "boss-temp-1")
        assert r.status_code == 303
        # Birinchi kirishda parol almashtirish majburiy.
        assert client.get("/", follow_redirects=False).headers["location"] == "/account/password"
        r = post(client, "/account/password",
                 {"current": "boss-temp-1", "new": "boss-real-pass", "confirm": "boss-real-pass"},
                 "/account/password")
        assert r.status_code == 303
        assert client.get("/").status_code == 200
        yield client


@pytest.fixture(scope="module")
def admins(boss):
    for username, branch in (("filial1", 1), ("filial2", 2)):
        r = post(boss, "/admin/users", {"username": username, "full_name": username.title(),
                                        "password": "parol-123", "role": "admin", "branch_id": branch},
                 "/admin/users")
        assert r.status_code == 303, r.text
    a1, a2 = TestClient(app), TestClient(app)
    assert login(a1, "filial1", "parol-123").status_code == 303
    assert login(a2, "filial2", "parol-123").status_code == 303
    return a1, a2


def entry(client, kind, values, day=None, branch="", note=""):
    data = {"kind": kind, "day": (day or today()).isoformat(), "branch": branch, "note": note}
    for name, qty in values.items():
        data[f"q_{pid(name)}"] = qty
    return post(client, "/entry", data, f"/entry?kind={kind}")


def test_parse_qty():
    assert parse_qty("2,5") == 2500
    assert parse_qty(" 1 250.75 ") == 1250750
    assert parse_qty("") is None
    for bad in ("abc", "-1", "0,0001", "NaN"):
        with pytest.raises(ValueError):
            parse_qty(bad)


def test_full_flow(boss, admins):
    a1, a2 = admins
    # Kirim
    r = entry(a1, "in", {"Kartoshka": "50", "Sabzi": "20,5"}, note="Nakladnoy 15")
    assert r.status_code == 303, r.text
    assert bal(1, "Kartoshka") == 50_000
    assert bal(1, "Sabzi") == 20_500

    # Qoldiqdan ko'p chiqim — hech narsa saqlanmaydi (Piyoz to'g'ri bo'lsa ham).
    r = entry(a1, "out", {"Kartoshka": "60", "Sabzi": "1"})
    assert r.status_code == 422
    assert "Qoldiq yetarli emas" in r.text
    assert bal(1, "Sabzi") == 20_500

    # To'g'ri chiqim
    assert entry(a1, "out", {"Kartoshka": "12,25"}).status_code == 303
    assert bal(1, "Kartoshka") == 37_750

    # Kun oxiri qoldiq sanash: 18 kg qoldi -> 2,5 kg chiqim avtomatik.
    assert entry(a1, "count", {"Sabzi": "18"}).status_code == 303
    assert bal(1, "Sabzi") == 18_000
    with SessionLocal() as db:
        last = db.scalars(select(Movement).order_by(Movement.id.desc())).first()
        assert last.kind == "out" and last.qty_milli == 2_500 and "Qoldiq sanash" in last.note

    # Sanalgan qoldiq hisobdagidan ko'p bo'lsa — xato.
    r = entry(a1, "count", {"Sabzi": "25"})
    assert r.status_code == 422 and "ko&#39;p" in r.text

    # Noto'g'ri son
    r = entry(a1, "in", {"Piyoz": "o'n"})
    assert r.status_code == 422 and "Son noto" in r.text

    # Filial admini juda eski sanaga yozolmaydi, kelajakka ham.
    assert entry(a1, "in", {"Piyoz": "5"}, day=today() - timedelta(days=30)).status_code == 422
    assert entry(a1, "in", {"Piyoz": "5"}, day=today() + timedelta(days=1)).status_code == 422
    # Superuser esa eski sanaga yoza oladi.
    assert entry(boss, "in", {"Piyoz": "5"}, day=today() - timedelta(days=30), branch="1").status_code == 303
    assert bal(1, "Piyoz") == 5_000


def test_branch_isolation(boss, admins):
    a1, a2 = admins
    # filial2 boshqa filialni so'rasa ham faqat o'zinikini ko'radi.
    page = a2.get("/movements?branch=1")
    assert "Nakladnoy 15" not in page.text
    assert "Nakladnoy 15" in a1.get("/movements").text
    assert "1-filial" not in a2.get("/?branch=1").text.split("<main")[1].split("</h1>")[0]

    # filial2 filial1 nomidan yozuv kirita olmaydi: yozuv o'z filialiga tushadi.
    assert entry(a2, "in", {"Guruch": "10"}, branch="1").status_code == 303
    assert bal(1, "Guruch") == 0
    assert bal(2, "Guruch") == 10_000

    # Boshqa filial yozuvini bekor qila olmaydi (hatto ko'ra olmaydi).
    with SessionLocal() as db:
        foreign = db.scalars(select(Movement).where(Movement.branch_id == 1)).first().id
    assert a2.get(f"/movements/{foreign}/cancel").status_code == 404
    r = post(a2, f"/movements/{foreign}/cancel", {"reason": "test"})
    assert r.status_code == 404

    # Admin sozlamalarga kira olmaydi (Mahsulotlar bundan mustasno: ko'ra va qo'sha oladi, tahrirlay olmaydi).
    for url in ("/admin/users", "/admin/branches", "/admin/backup", "/admin/audit"):
        assert a1.get(url).status_code == 403
    assert a1.get("/admin/products").status_code == 200
    assert a1.get(f"/admin/products/{pid('Un')}").status_code == 403

    # Hisobot: admin faqat o'z filiali bo'yicha.
    rep = a2.get("/reports?preset=month&branch=1")
    assert "2-filial" in rep.text and "Guruch" in rep.text
    assert "Kartoshka" not in rep.text  # kartoshka faqat 1-filialda bor
    # Superuser hammasini ko'radi.
    sup = boss.get("/")
    assert "1-filial" in sup.text and "2-filial" in sup.text and "10-filial" in sup.text


def test_cancel_rules(boss, admins):
    a1, _ = admins
    entry(a1, "in", {"Un": "10"})
    entry(a1, "out", {"Un": "8"})
    with SessionLocal() as db:
        un_in = db.scalars(select(Movement).where(Movement.product_id == pid("Un"), Movement.kind == "in")).first()
        un_out = db.scalars(select(Movement).where(Movement.product_id == pid("Un"), Movement.kind == "out")).first()
    # Kirimni bekor qilib bo'lmaydi: undan keyin chiqim bor, qoldiq manfiy bo'lib qoladi.
    r = post(a1, f"/movements/{un_in.id}/cancel", {"reason": "xato"}, f"/movements/{un_in.id}/cancel")
    assert r.status_code == 422
    # Sababsiz bekor qilish mumkin emas.
    r = post(a1, f"/movements/{un_out.id}/cancel", {"reason": ""}, f"/movements/{un_out.id}/cancel")
    assert r.status_code == 422
    # Chiqimni bekor qilish — qoldiq tiklanadi, yozuv o'chmaydi.
    r = post(a1, f"/movements/{un_out.id}/cancel", {"reason": "miqdor xato"}, f"/movements/{un_out.id}/cancel")
    assert r.status_code == 303
    assert bal(1, "Un") == 10_000
    with SessionLocal() as db:
        m = db.get(Movement, un_out.id)
        assert m is not None and m.cancelled_at is not None and m.cancel_reason == "miqdor xato"
    assert "Bekor qilingan" in a1.get("/movements?status=cancelled").text


def test_reports_and_excel(boss, admins):
    a1, _ = admins
    t = today()
    with SessionLocal() as db:
        rep = period_report(db, 1, t.replace(day=1), t)
    rows = {r["product"].name: r for r in rep["rows"]}
    assert rows["Kartoshka"]["inc"] == 50_000 and rows["Kartoshka"]["out"] == 12_250
    assert rows["Kartoshka"]["closing"] == 37_750

    for client, url in ((a1, "/reports?preset=3m"), (a1, f"/reports/product?product={pid('Kartoshka')}&preset=30"),
                        (boss, "/reports?preset=2m"), (boss, "/reports?month=" + t.strftime("%Y-%m")),
                        (a1, "/movements"), (boss, "/movements?branch=")):
        assert client.get(url).status_code == 200, url
    page = a1.get(f"/reports/product?product={pid('Kartoshka')}&preset=today")
    assert "37,75" in page.text

    for client, url in ((a1, "/reports.xlsx?preset=month"), (boss, "/reports.xlsx?preset=3m"),
                        (a1, f"/reports/product.xlsx?product={pid('Sabzi')}&preset=30"),
                        (boss, "/movements.xlsx")):
        r = client.get(url)
        assert r.status_code == 200, url
        wb = load_workbook(io.BytesIO(r.content))
        assert wb.sheetnames
    wb = load_workbook(io.BytesIO(boss.get("/reports.xlsx?preset=month").content))
    assert "Filiallar - chiqim" in wb.sheetnames


def test_admin_pages(boss):
    for url in ("/admin/users", "/admin/products", "/admin/branches", "/admin/audit", "/admin/backup",
                "/admin/users/1", "/admin/products/1", "/admin/branches/1", "/entry?kind=count&branch=3"):
        assert boss.get(url).status_code == 200, url
    r = post(boss, "/admin/products", {"name": "Baliq", "unit": "kg", "category": "Go'sht", "min_qty": "2"},
             "/admin/products")
    assert r.status_code == 303
    r = post(boss, "/admin/products", {"name": "baliq", "unit": "kg"}, "/admin/products")
    assert r.status_code == 422  # takroriy nom
    r = post(boss, "/admin/branches", {"name": "11-filial", "address": "Yunusobod"}, "/admin/branches")
    assert r.status_code == 303
    # Oxirgi superuserni bloklab bo'lmaydi.
    r = post(boss, "/admin/users/1", {"full_name": "x", "role": "superuser", "is_active": ""}, "/admin/users/1")
    assert r.status_code == 422
    # Backup
    r = post(boss, "/admin/backup/run", {}, "/admin/backup")
    assert r.status_code == 303
    page = boss.get("/admin/backup").text
    name = re.search(r"/admin/backup/file/(restaran-[\w-]+\.db)", page).group(1)
    assert boss.get(f"/admin/backup/file/{name}").content[:15] == b"SQLite format 3"
    assert boss.get("/admin/backup/file/..%2Fsecret_key").status_code == 404


def test_reports_pdf(boss, admins):
    a1, _ = admins
    for client, url in (
        (a1, "/reports.pdf?preset=month"), (boss, "/reports.pdf?preset=3m"),
        (a1, f"/reports/product.pdf?product={pid('Sabzi')}&preset=30"), (boss, "/movements.pdf"),
    ):
        r = client.get(url)
        assert r.status_code == 200, url
        assert r.headers["content-type"] == "application/pdf"
        assert r.content.startswith(b"%PDF")


def test_registration_flow():
    anon = TestClient(app)
    token = csrf(anon, "/register")
    r = anon.post("/register", data={
        "csrf_token": token, "full_name": "Yangi Admin", "username": "yangi.admin",
        "password": "parol-999", "confirm": "parol-999", "branch_id": "3",
    }, follow_redirects=False)
    assert r.status_code == 303
    # Tasdiqlanmaguncha kira olmaydi.
    r = login(anon, "yangi.admin", "parol-999")
    assert r.status_code == 403 and "tasdiqlanmagan" in r.text
    with SessionLocal() as db:
        from app.models import STATUS_PENDING, User
        pending = db.scalar(select(User).where(User.username == "yangi.admin"))
        assert pending.status == STATUS_PENDING

    with TestClient(app) as boss:
        assert login(boss, "boss", "boss-real-pass").status_code == 303
        assert "yangi.admin" in boss.get("/admin/requests").text
        post(boss, f"/admin/requests/{pending.id}/approve", {}, "/admin/requests")
    # Endi kira oladi.
    assert login(anon, "yangi.admin", "parol-999").status_code == 303

    # Rad etilgan so'rov butunlay o'chadi.
    token = csrf(anon, "/register")
    anon.post("/register", data={
        "csrf_token": token, "full_name": "Rad Etiladi", "username": "rad.etiladi",
        "password": "parol-999", "confirm": "parol-999", "branch_id": "3",
    })
    with SessionLocal() as db:
        from app.models import User
        rejected = db.scalar(select(User).where(User.username == "rad.etiladi"))
    with TestClient(app) as boss:
        login(boss, "boss", "boss-real-pass")
        post(boss, f"/admin/requests/{rejected.id}/reject", {}, "/admin/requests")
    with SessionLocal() as db:
        from app.models import User
        assert db.scalar(select(User).where(User.username == "rad.etiladi")) is None


def test_user_delete(boss, admins):
    a1, _ = admins
    # Yozuvi bor foydalanuvchini o'chirib bo'lmaydi.
    with SessionLocal() as db:
        from app.models import User
        f1 = db.scalar(select(User).where(User.username == "filial1"))
    r = post(boss, f"/admin/users/{f1.id}/delete", {}, f"/admin/users/{f1.id}")
    assert r.status_code == 422 and "bloklang" in r.text
    with SessionLocal() as db:
        from app.models import User
        assert db.get(User, f1.id) is not None

    # O'zini o'chira olmaydi.
    r = post(boss, "/admin/users/1/delete", {}, "/admin/users/1")
    assert r.status_code == 422 and "chira olmaysiz" in r.text

    # Yozuvi yo'q foydalanuvchi butunlay o'chadi.
    post(boss, "/admin/users", {"username": "bosh.yozuvsiz", "full_name": "Bo'sh", "password": "parol-123",
                                "role": "admin", "branch_id": "5"}, "/admin/users")
    with SessionLocal() as db:
        from app.models import User
        fresh = db.scalar(select(User).where(User.username == "bosh.yozuvsiz"))
    r = post(boss, f"/admin/users/{fresh.id}/delete", {}, f"/admin/users/{fresh.id}")
    assert r.status_code == 303
    with SessionLocal() as db:
        from app.models import User
        assert db.get(User, fresh.id) is None


def test_security(boss):
    anon = TestClient(app)
    r = anon.get("/reports", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    # CSRF tokensiz POST rad etiladi.
    assert boss.post("/entry", data={"kind": "in"}).status_code == 400
    # Parolni taxmin qilish cheklanadi.
    for _ in range(5):
        assert login(anon, "filial1", "notogri").status_code == 401
    assert login(anon, "filial1", "parol-123").status_code == 429
    assert anon.get("/health").json() == {"ok": True}
