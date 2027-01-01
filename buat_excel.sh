#!/usr/bin/env sh
# Buat Excel daftar taruhan VIRTUAL. Opsional: sh buat_excel.sh berkas-odds-terisi.xlsx
file=""
if [ -n "$1" ]; then
  file="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
fi
cd "$(dirname "$0")" || exit 1
sh siapkan.sh || exit 1
if [ -n "$file" ]; then
  exec .venv/bin/python -m edge_sim picks --odds-file "$file" --open
fi
exec .venv/bin/python -m edge_sim picks --open
