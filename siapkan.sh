#!/usr/bin/env sh
# Siapkan lingkungan Python (sekali saja). Dipanggil buat_excel.sh dan jalankan_web.sh.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] && exit 0
python3 -m venv .venv && .venv/bin/python -m pip install -e . || exit 1
[ -f .env ] || cp .env.example .env
