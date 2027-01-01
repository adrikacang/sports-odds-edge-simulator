#!/usr/bin/env sh
# Siapkan lingkungan Python bila belum lengkap. Dipanggil buat_excel.sh dan jalankan_web.sh.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] && .venv/bin/python -c "import edge_sim, fastapi, openpyxl, sqlalchemy" 2>/dev/null && exit 0
[ -x .venv/bin/python ] || python3 -m venv .venv || exit 1
.venv/bin/python -m pip install -e . || exit 1
[ -f .env ] || cp .env.example .env
