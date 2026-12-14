@echo off
title Ombor hisobi
cd /d "%~dp0"

REM ---- ZIP chiqarilganmi? ----
if not exist "app\main.py" (
  echo [XATO] Sayt fayllari topilmadi.
  echo ZIP faylni avval chiqarib oling: ZIP ustida o'ng tugma - Extract All.
  echo Keyin chiqarilgan papkadagi ombor_hisobi\run.bat ni ishga tushiring.
  pause
  exit /b 1
)

REM ---- Python 3.10+ ni topish ----
set "PY="
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
if not defined PY (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  echo [XATO] Python 3.10 yoki undan yangisi topilmadi.
  echo 1. https://www.python.org/downloads/ saytidan Python'ni yuklab oling.
  echo 2. O'rnatishning birinchi oynasida "Add python.exe to PATH" belgisini albatta qo'ying.
  echo 3. O'rnatib bo'lgach, bu faylni qaytadan ishga tushiring.
  pause
  exit /b 1
)

REM ---- Birinchi ishga tushirish: muhit va kutubxonalar ----
if not exist ".venv\Scripts\python.exe" (
  echo Birinchi ishga tushirish: Python muhiti yaratilmoqda...
  %PY% -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo [XATO] Python muhitini yaratib bo'lmadi. Yuqoridagi xabarni o'qing.
  pause
  exit /b 1
)
if not exist ".venv\.installed" (
  echo Kerakli kutubxonalar o'rnatilmoqda, 1-3 daqiqa kuting. Internet kerak.
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt && echo ok> ".venv\.installed"
)
if not exist ".venv\.installed" (
  echo [XATO] Kutubxonalarni o'rnatib bo'lmadi. Internetni tekshirib, qaytadan urinib ko'ring.
  pause
  exit /b 1
)

REM ---- Saytni ishga tushirish ----
echo.
echo ==========================================================
echo   Sayt ishga tushmoqda:  http://localhost:8000
echo   Birinchi kirish:  login superadmin,  parol admin12345
echo   Bu qora oynani YOPMANG - yopsangiz sayt to'xtaydi.
echo ==========================================================
echo.
start "" /min cmd /c "timeout /t 5 /nobreak >nul & start http://localhost:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1

echo.
echo Sayt to'xtadi. Yuqorida xato yozilgan bo'lsa, shu oynani rasmga olib yuboring.
echo "10048" yoki "address already in use" degani: sayt boshqa oynada allaqachon ochiq.
pause
