#!/usr/bin/env bash
# Linux / macOS: tez ishga tushirish.  ./run.sh   ->  http://localhost:8000
set -e
cd "$(dirname "$0")"
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  echo "[XATO] Python 3.10 yoki undan yangisi kerak: https://www.python.org/downloads/" >&2
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "Birinchi ishga tushirish: Python muhiti yaratilmoqda..."
  python3 -m venv .venv
fi
if [ ! -f .venv/.installed ]; then
  echo "Kerakli kutubxonalar o'rnatilmoqda, 1-3 daqiqa kuting..."
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
  touch .venv/.installed
fi
echo "Sayt ishga tushmoqda: http://localhost:${PORT:-8000}  (to'xtatish: Ctrl+C)"
exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
