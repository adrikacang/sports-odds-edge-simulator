#!/usr/bin/env sh
# Nyalakan n8n dan semua layanan di Docker, lalu pasang workflow. Aman dijalankan berulang.
cd "$(dirname "$0")" || exit 1
sh siapkan.sh || exit 1
exec .venv/bin/python scripts/start_n8n.py "$@"
