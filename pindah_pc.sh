#!/usr/bin/env sh
# Pindahkan kunci API, data, dan catatan taruhan ke PC lain.
# PC lama: sh pindah_pc.sh. PC baru: sh pindah_pc.sh pindahan-edge-sim-....zip
file=""
if [ -n "$1" ]; then
  file="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
fi
cd "$(dirname "$0")" || exit 1
sh siapkan.sh || exit 1
exec .venv/bin/python scripts/move_pc.py ${file:+"$file"}
