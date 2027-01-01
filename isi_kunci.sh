#!/usr/bin/env sh
# Simpan kunci API ke .env. Tanpa layar, sebutkan namanya: sh isi_kunci.sh BALLDONTLIE_API_KEY
cd "$(dirname "$0")" || exit 1
sh siapkan.sh || exit 1
exec .venv/bin/python scripts/set_key.py "$@"
