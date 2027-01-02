"""Pindahkan simulator ke PC lain: kunci API, pengaturan, data, dan catatan taruhan yang tidak ikut ke GitHub.

    python scripts/move_pc.py                  PC lama: buat pindahan-edge-sim-<waktu>.zip
    python scripts/move_pc.py pindahan.zip     PC baru: pasang isinya

Dipanggil pindah_pc.bat / pindah_pc.sh. Zip-nya berisi kunci API: pindahkan lewat USB, jangan diunggah.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from set_key import write_env
from start_n8n import ROOT, docker, ensure_docker, succeeds

LEDGER = "ledger-docker.sql"
SETTINGS = (".env", "config.yaml", "CATATAN-SESI.md")
# Sudah ada di GitHub, bisa diunduh lagi, atau berkas kunci milik program yang sedang terbuka.
SKIP = re.compile(r"data/(sample|datasets/_raw)/|.*\.lock$|.*/~\$")
NEXT_STEPS = """
Berkas ini berisi kunci API Anda. Pindahkan lewat USB, jangan diunggah atau dibagikan.

Di PC baru:
  1. Pasang Git, Python 3.11 atau lebih baru, dan Docker Desktop.
  2. git clone https://github.com/adrikacang/sports-odds-edge-simulator.git
  3. Seret berkas zip ini ke pindah_pc.bat di folder hasil clone (Linux: sh pindah_pc.sh berkas.zip).
  4. Jalankan jalankan_n8n.bat, lalu buat akun pemilik n8n di halaman yang terbuka.

Setelah PC baru jalan, hentikan yang di sini supaya kuota API tidak terpakai dua kali: docker compose stop
"""


def has_docker_ledger() -> bool:
    # Yang dibaca hanya nama proyeknya; kata sandi pengganti dipakai karena compose menolak bila .env belum diisi.
    config = docker("compose", "config", "--format", "json", capture_output=True,
                    env={**os.environ, "POSTGRES_PASSWORD": "x"})
    return config.returncode == 0 and succeeds("volume", "inspect", f"{json.loads(config.stdout)['name']}_pgdata")


def database(*command: str, data: bytes = b"") -> bytes:
    """Jalankan perintah di kontainer database. Memakai byte, karena mode teks Windows mengubah akhir baris datanya."""
    if docker("compose", "up", "-d", "--wait", "db").returncode:
        sys.exit("Database Docker gagal dinyalakan. Baca pesan di atas.")
    done = subprocess.run(["docker", "compose", "exec", "-T", "db", *command], cwd=ROOT, input=data, capture_output=True)
    if done.returncode:
        sys.exit(f"{command[0]} gagal:\n{done.stderr.decode('utf-8', 'replace')}")
    return done.stdout


def pack() -> Path:
    ledger = None
    if shutil.which("docker"):
        ensure_docker()
        if has_docker_ledger():
            ledger = database("pg_dump", "-U", "edge", "-d", "edge", "--clean", "--if-exists")
    target = ROOT / f"pindahan-edge-sim-{datetime.now():%Y%m%d-%H%M}.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as bundle:
        for path in [*(ROOT / name for name in SETTINGS), *sorted((ROOT / "data").rglob("*"))]:
            name = path.relative_to(ROOT).as_posix()
            if path.is_file() and not SKIP.match(name):
                bundle.write(path, name)
        if ledger:
            bundle.writestr(LEDGER, ledger)
    return target


def merge_env(text: str) -> None:
    """Salin nilai yang terisi. Kata sandi database yang sudah dipakai PC ini dipertahankan."""
    env = ROOT / ".env"
    if not env.is_file():
        shutil.copy(ROOT / ".env.example", env)
    own_password = re.search(r"(?m)^POSTGRES_PASSWORD=[^\S\n]*\S", env.read_text(encoding="utf-8-sig"))
    for line in text.splitlines():
        name, _, value = line.partition("=")
        if re.fullmatch(r"[A-Z0-9_]+", name) and value.strip() and not (own_password and name == "POSTGRES_PASSWORD"):
            write_env(env, name, value)


def same_text(path: Path, data: bytes) -> bool:
    """Beda akhir baris saja tidak dihitung: Git di Windows memakai CRLF, dan menimpanya dengan LF menghambat git pull."""
    return path.is_file() and path.read_bytes().splitlines() == data.splitlines()


def unpack(source: Path) -> None:
    with ZipFile(source) as bundle:
        names = bundle.namelist()
        if ".env" not in names:
            sys.exit("Ini bukan berkas pindahan. Buat dulu di PC lama dengan pindah_pc.")
        if LEDGER in names:
            ensure_docker()
        if (ROOT / "data" / "edge_sim.db").is_file() or (LEDGER in names and has_docker_ledger()):
            answer = input("PC ini sudah punya catatan taruhan. Ganti dengan isi berkas pindahan? (y/T) ")
            if answer.strip().lower() != "y":
                sys.exit("Dibatalkan. Tidak ada yang diubah.")
        merge_env(bundle.read(".env").decode("utf-8-sig"))
        for name in names:
            if name in (".env", LEDGER) or (name == "config.yaml" and same_text(ROOT / name, bundle.read(name))):
                continue
            bundle.extract(name, ROOT)
        if LEDGER in names:  # -1: satu transaksi, jadi pemulihan yang gagal tidak meninggalkan ledger setengah jadi
            database("psql", "-U", "edge", "-d", "edge", "-q", "-1", "-v", "ON_ERROR_STOP=1", data=bundle.read(LEDGER))


def main() -> None:
    if len(sys.argv) > 1:
        unpack(Path(sys.argv[1]))
        print("Selesai. Kunci API, pengaturan, data, dan catatan taruhan sudah terpasang.\n"
              "Lanjutkan dengan jalankan_n8n.bat (Linux: sh jalankan_n8n.sh).")
    else:
        print("Mengumpulkan kunci API, pengaturan, data, dan catatan taruhan...")
        target = pack()
        print(f"Selesai: {target} ({target.stat().st_size / 1e6:.0f} MB)\n{NEXT_STEPS}")


if __name__ == "__main__":
    main()
