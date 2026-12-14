# Ombor hisobi: kafe filiallari uchun mahsulot kirim-chiqimi

Bu veb-sayt kafe filiallarida mahsulot (kartoshka, sabzi, piyoz, go'sht, un...) hisobini yuritadi:

- **Kirim**: har kuni kelgan mahsulot kiritiladi.
- **Chiqim**: kun davomida ishlatilgan miqdor kiritiladi.
- **Qoldiq sanash**: kechqurun omborda qolgan haqiqiy miqdor kiritiladi, ishlatilgan miqdor (chiqim) avtomatik hisoblanadi.
- **Qoldiq** har doim avtomatik hisoblanadi: `kirim − chiqim`.
- **Hisobotlar**: istalgan davr uchun (bugun, kecha, 7 kun, shu oy, o'tgan oy, 30 kun, 2 oy, 3 oy, istalgan oy yoki sanalar oralig'i):
  boshlang'ich qoldiq, kirim, chiqim, yakuniy qoldiq, o'rtacha kunlik chiqim, oylar kesimida, filiallar kesimida.
- **Mahsulot bo'yicha kunlik statistika**: har kuni qancha keldi, qancha ishlatildi, kun oxirida qancha qoldi (grafik bilan).
- **Excel**: barcha hisobot va tarixni `.xlsx` qilib yuklab olish mumkin.

## Rollar

| Rol | Nimani ko'radi | Nima qila oladi |
|---|---|---|
| **Superuser** (1 ta yoki undan ko'p) | Barcha filiallarni | Hamma narsa: filiallar, adminlar, mahsulotlar ro'yxati, istalgan sana bilan yozuv, istalgan yozuvni bekor qilish, audit jurnali, zaxira nusxa |
| **Filial admini** (har filialga 1 yoki bir nechta) | **Faqat o'z filialini** | O'z filiali uchun kirim, chiqim, qoldiq sanash; tarix va hisobotlarni ko'rish; oxirgi 3 kunlik o'z yozuvini sabab bilan bekor qilish |

Filial admini boshqa filialning ma'lumotini hech qanday yo'l bilan ko'ra olmaydi va unga yozuv kirita olmaydi. Bu testlar bilan tekshirilgan.

## Ma'lumotlar hech qachon o'chirilmaydi

- Kirim/chiqim yozuvlarini o'chirish tugmasi yo'q. Xato yozuv faqat **bekor qilinadi**: kim, qachon va nima sababdan bekor qilgani yoziladi. Yozuv tarixda qoladi, lekin qoldiqqa kirmaydi.
- Filial, foydalanuvchi va mahsulot ham o'chirilmaydi, faqat "nofaol" qilinadi.
- Qoldiqdan ko'p chiqim kiritib bo'lmaydi. Orqa sana bilan kiritilganda ham, keyingi kunlarda qoldiq manfiy bo'lib qolmasligi tekshiriladi.
- Har bir muhim amal (kirish, yozuv, bekor qilish, sozlama o'zgarishi) **audit jurnali**ga yoziladi.
- Har kuni bazaning to'liq **zaxira nusxasi** avtomatik olinadi (oxirgi 60 kunlik saqlanadi). Superuser "Zaxira" bo'limidan nusxani yuklab olishi mumkin.
- Miqdorlar butun son bo'lib saqlanadi (mingdan bir aniqlikda), shuning uchun yig'indilarda yaxlitlash xatosi bo'lmaydi.

## Tez ishga tushirish (kompyuterda sinab ko'rish)

`http://localhost:8000` faqat sayt **shu kompyuterda ishga tushirilgan** bo'lsa ochiladi.

**Windows:**

1. Python'ni o'rnating: https://www.python.org/downloads/ (3.10 yoki yangisi). O'rnatishning birinchi oynasida **"Add python.exe to PATH"** belgisini albatta qo'ying.
2. GitHub sahifasida **Code**, keyin **Download ZIP** ni bosing.
3. ZIP faylni **chiqarib oling**: ustida o'ng tugma, keyin **Extract All**. ZIP ichidan to'g'ridan-to'g'ri ishga tushirsangiz, ishlamaydi.
4. Chiqarilgan papkada `ombor_hisobi` ichidagi `run.bat` ni ikki marta bosing.
5. Qora oyna ochiladi. Birinchi marta kutubxonalar o'rnatiladi (1–3 daqiqa, internet kerak). Keyin brauzer o'zi http://localhost:8000 ni ochadi.
6. Windows "Brandmauer" (Firewall) ruxsat so'rasa, **Ruxsat berish** ni bosing.
7. **Qora oynani yopmang**: yopsangiz, sayt to'xtaydi.

**Linux / macOS:**

```bash
cd ombor_hisobi
./run.sh
```

So'ng brauzerda oching: http://localhost:8000

Birinchi kirish:

- Login: `superadmin`
- Parol: `admin12345`

Birinchi kirishda tizim parolni almashtirishni so'raydi.

### Birinchi sozlash (superuser)

1. **Filiallar** bo'limida 10 ta filial avtomatik yaratilgan (`1-filial` … `10-filial`). Ularni haqiqiy nomlarga o'zgartiring.
2. **Mahsulotlar** bo'limida ro'yxatni to'g'rilang: keraksizlarini nofaol qiling, yangilarini qo'shing. Xohlasangiz, "minimal qoldiq" belgilang: qoldiq shundan kamaysa, sariq rangda ogohlantiradi.
3. **Foydalanuvchilar** bo'limida har filial uchun admin yarating: login, vaqtinchalik parol, filial. Admin birinchi kirishda parolini o'zi almashtiradi.

### Filial admini har kuni nima qiladi

1. Mol kelganda: **Kirim**, keyin kelgan miqdorlarni yozib **Saqlash**.
2. Kun davomida yoki kun oxirida: **Chiqim** (ishlatilgan miqdor) *yoki* **Qoldiq sanash** (omborda qolgan haqiqiy miqdor; chiqimni tizim o'zi hisoblaydi).
3. Xato kiritilsa: **Tarix**, so'ng **Bekor qilish** (sababi bilan), keyin to'g'ri miqdorni qaytadan kiritish.

Sayt telefonda ham qulay ishlaydi.

## Serverga o'rnatish (doimiy ishlashi uchun)

8–10 ta filial uchun eng oddiy VPS yetarli (1 CPU, 1 GB RAM). Ubuntu 22.04/24.04 misolida:

```bash
sudo apt update && sudo apt install -y python3 python3-venv nginx git
sudo useradd --system --create-home --home-dir /opt/ombor_hisobi ombor
sudo git clone https://github.com/mirjalolqalandarov/Restaran.git /tmp/restaran
sudo cp -r /tmp/restaran/ombor_hisobi/. /opt/ombor_hisobi/
sudo chown -R ombor:ombor /opt/ombor_hisobi
cd /opt/ombor_hisobi
sudo -u ombor python3 -m venv .venv
sudo -u ombor .venv/bin/pip install -r requirements.txt
sudo -u ombor cp .env.example .env    # kerak bo'lsa tahrirlang: sudo nano .env
```

Avtomatik ishga tushadigan xizmat (server qayta yoqilsa ham ishlaydi):

```bash
sudo cp deploy/ombor.service /etc/systemd/system/ombor.service
sudo systemctl daemon-reload
sudo systemctl enable --now ombor
sudo systemctl status ombor
```

Nginx va HTTPS (domen bo'lsa):

```bash
sudo cp deploy/nginx.conf /etc/nginx/sites-available/ombor   # ichidagi domen nomini o'zgartiring
sudo ln -s /etc/nginx/sites-available/ombor /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx && sudo certbot --nginx -d ombor.example.uz
```

HTTPS yoqilgandan keyin `.env` faylida `COOKIE_SECURE=1` qilib, `sudo systemctl restart ombor` bering.

### Docker bilan (muqobil)

```bash
cd ombor_hisobi
cp .env.example .env
docker compose up -d --build
```

Ma'lumotlar `ombor_hisobi/data/` papkasida saqlanadi. Konteyner yangilansa ham ular o'chmaydi.

### Yangilash

```bash
cd /tmp/restaran && sudo git pull
sudo rsync -a --exclude data --exclude .env --exclude .venv /tmp/restaran/ombor_hisobi/ /opt/ombor_hisobi/
sudo chown -R ombor:ombor /opt/ombor_hisobi
sudo -u ombor /opt/ombor_hisobi/.venv/bin/pip install -r /opt/ombor_hisobi/requirements.txt
sudo systemctl restart ombor
```

## Zaxira nusxa va tiklash

- Avtomatik: har kuni `data/backups/restaran-YYYY-MM-DD.db`.
- Qo'lda: sayt ichida **Zaxira**, so'ng "Hozir zaxira nusxa yaratish", yoki serverda `python -m app.cli backup`.
- **Tavsiya:** haftada bir marta nusxani yuklab olib, boshqa joyda (bulut, fleshka) saqlang. Server diski buzilsa, shu nusxa qutqaradi.
- Tiklash: xizmatni to'xtating (`sudo systemctl stop ombor`), `data/restaran.db` faylini kerakli nusxa bilan almashtiring, `data/restaran.db-wal` va `data/restaran.db-shm` fayllari bo'lsa o'chiring, xizmatni yoqing.

## Parolni unutganda

```bash
cd /opt/ombor_hisobi
sudo -u ombor .venv/bin/python -m app.cli reset-password superadmin
```

Yangi superuser qo'shish uchun: `python -m app.cli create-superuser LOGIN`.

## Sozlamalar (`.env`)

| O'zgaruvchi | Standart | Ma'nosi |
|---|---|---|
| `SUPERUSER_USERNAME` / `SUPERUSER_PASSWORD` | `superadmin` / `admin12345` | Birinchi ishga tushirishda yaratiladigan superuser |
| `INITIAL_BRANCHES` | `10` | Birinchi ishga tushirishda nechta filial yaratilsin |
| `SEED_PRODUCTS` | `1` | Namunaviy mahsulotlar ro'yxati qo'shilsinmi |
| `APP_TIMEZONE` | `Asia/Tashkent` | "Bugun" shu vaqt mintaqasi bo'yicha |
| `BACKDATE_DAYS` | `3` | Filial admini necha kun orqaga yozuv kirita oladi / bekor qila oladi |
| `SESSION_HOURS` | `12` | Harakatsiz turganda sessiya qancha vaqtda tugaydi |
| `COOKIE_SECURE` | `0` | HTTPS bo'lsa `1` qiling |
| `DATA_DIR` | `./data` | Baza, zaxira nusxalar, maxfiy kalit papkasi |
| `AUTO_BACKUP` / `BACKUP_KEEP_DAYS` | `1` / `60` | Kunlik avtomatik zaxira va saqlash muddati |
| `DATABASE_URL` | SQLite | PostgreSQL uchun: `postgresql+psycopg://user:pass@host/db` (avval `pip install "psycopg[binary]"`) |

## Texnik tafsilotlar

- Python, **FastAPI**, SQLAlchemy 2, Jinja2 shablonlar (sahifalar serverda tayyorlanadi, JavaScript faqat qulaylik uchun).
- Baza: **SQLite** (WAL rejimi, `synchronous=FULL`: elektr o'chsa ham saqlangan yozuv yo'qolmaydi). 10 ta filial uchun bemalol yetadi. Kerak bo'lsa PostgreSQL'ga o'tish mumkin.
- Bir filialga bir vaqtda ikki kishi yozsa ham qoldiq buzilmaydi: yozuvlar filial bo'yicha navbat bilan saqlanadi.
- Xavfsizlik: parollar PBKDF2 bilan shifrlanadi; har bir formada CSRF himoyasi bor; 5 marta noto'g'ri paroldan keyin login 5 daqiqaga bloklanadi; parol o'zgarsa eski sessiyalar yopiladi.
- `GET /health` serverni kuzatish uchun (`{"ok": true}`).

### Testlar

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

### Papka tuzilishi

```
ombor_hisobi/
├── app/
│   ├── main.py          # ilova, xatolarni ushlash, xavfsizlik sarlavhalari
│   ├── config.py        # sozlamalar (.env)
│   ├── models.py        # jadvallar: filial, foydalanuvchi, mahsulot, harakat, audit
│   ├── services.py      # qoldiq va hisobot hisob-kitoblari
│   ├── web.py           # kirish tekshiruvi, rollar, formatlash
│   ├── backup.py        # zaxira nusxa
│   ├── cli.py           # buyruq qatori: parol tiklash, zaxira
│   ├── routes/          # sahifalar: kirish, qoldiq, kirim/chiqim, tarix, hisobot, sozlamalar
│   ├── templates/       # HTML shablonlar
│   └── static/          # CSS, JS
├── tests/               # avtomatik testlar
├── deploy/              # systemd va nginx namunalari
├── Dockerfile, docker-compose.yml
├── run.sh, run.bat      # tez ishga tushirish
└── requirements.txt
```
