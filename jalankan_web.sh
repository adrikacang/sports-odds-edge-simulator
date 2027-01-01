#!/usr/bin/env sh
# Dashboard lokal di http://127.0.0.1:8000 (Ctrl+C untuk berhenti).
cd "$(dirname "$0")" || exit 1
sh siapkan.sh || exit 1
exec .venv/bin/python -m edge_sim web --open
