"""Nyalakan semua layanan Docker, lalu pasang dan aktifkan kedua workflow n8n.

Dipanggil jalankan_n8n.bat / jalankan_n8n.sh. Aman dijalankan berulang: workflow yang sudah ada tidak ditimpa.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import socket
import string
import subprocess
import sys
import time
import webbrowser
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / "n8n" / "workflows"
IMAGE = "edge-sim:local"
HEALTH = {
    "odds": "http://127.0.0.1:8001/health",
    "decision": "http://127.0.0.1:8002/health",
    "news": "http://127.0.0.1:8003/health",
    "web": "http://127.0.0.1:8000/health",
    "n8n": "http://127.0.0.1:5678/healthz/readiness",  # /healthz saja sudah 200 sebelum databasenya siap
}
START_TIMEOUT = 180  # detik; image sudah siap, jadi lebih lama dari ini berarti macet
STUCK = """
Docker tidak bisa menyalakan kontainer. Di Windows, periksa fitur virtualisasinya:
  1. Buka "Turn Windows features on or off", centang "Virtual Machine Platform" dan
     "Windows Hypervisor Platform", lalu OK.
  2. Start > Power > "Update and restart". Bila pilihan itu ada, jangan pilih "Restart" biasa:
     pemasangan fiturnya ikut tertunda.
  3. Jalankan berkas ini lagi.
Bila masih macet, naikkan memori Docker ke 4 GB (Docker Desktop > Settings > VM resources).
Rincian: docker compose ps -a   dan   docker compose logs
"""


def docker(*args: str, **options) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], cwd=ROOT, text=True, encoding="utf-8", errors="replace", **options)


def succeeds(*args: str, timeout: float = 30) -> bool:
    # DEVNULL, bukan pipa: proses anak Docker Desktop bisa menahan pipa terbuka dan membuat skrip menggantung.
    try:
        return docker(*args, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def ensure_password(env: Path) -> bool:
    """Isi POSTGRES_PASSWORD dengan nilai acak bila kosong. Nilainya tidak pernah ditampilkan."""
    text = env.read_text(encoding="utf-8-sig")
    found = re.search(r"(?m)^POSTGRES_PASSWORD=(.*)$", text)
    if found and found[1].strip():
        return False
    line = "POSTGRES_PASSWORD=" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(28))
    text = text[:found.start()] + line + text[found.end():] if found else f"{text.rstrip()}\n{line}\n"
    env.write_text(text, encoding="utf-8")
    return True


def ensure_docker() -> None:
    if not shutil.which("docker"):
        sys.exit("Docker belum terpasang: https://docs.docker.com/get-started/get-docker/")
    if succeeds("info"):
        return
    print("Membuka Docker Desktop...")
    succeeds("desktop", "start", timeout=180)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if succeeds("info"):
            return
        time.sleep(3)
    sys.exit("Docker belum berjalan. Buka Docker Desktop, tunggu sampai siap, lalu jalankan lagi.")


def ensure_port_free() -> None:
    """Dashboard lokal (jalankan_web) dan dashboard Docker sama-sama memakai port 8000."""
    running = docker("compose", "ps", "--services", "--status", "running", capture_output=True).stdout.split()
    with socket.socket() as probe:
        probe.settimeout(1)
        if "web" not in running and probe.connect_ex(("127.0.0.1", 8000)) == 0:
            sys.exit("Port 8000 sedang dipakai. Tutup dulu jendela jalankan_web, lalu jalankan lagi.")


def prepare_images() -> None:
    print("Menyiapkan image. Pertama kali mengunduh sekitar 0,5 GB; selanjutnya cepat.")
    docker("compose", "pull", "--policy", "missing", "--ignore-buildable", "--quiet")
    if docker("compose", "build", "--quiet").returncode:
        if not succeeds("image", "inspect", IMAGE):
            sys.exit("Image aplikasi gagal dibuat. Periksa internet, lalu jalankan lagi.")
        print("Image tidak bisa diperbarui (mungkin belum ada internet). Yang dipakai adalah image sebelumnya.")


def start_containers() -> None:
    print("Menyalakan layanan. Bila Docker Desktop meminta izin berbagi folder, pilih Yes.")
    process = subprocess.Popen(["docker", "compose", "up", "-d", "--no-build"], cwd=ROOT)
    try:
        code = process.wait(START_TIMEOUT)
    except subprocess.TimeoutExpired:
        if os.name == "nt":  # kill() hanya menghentikan docker.exe, bukan docker-compose.exe di bawahnya
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        else:
            process.terminate()
        sys.exit(STUCK)
    if code:
        sys.exit("Layanan gagal dinyalakan. Baca pesan Docker di atas.")


def wait_until_healthy(limit: float = 180) -> None:
    deadline = time.monotonic() + limit
    waiting = dict(HEALTH)
    while waiting and time.monotonic() < deadline:
        for name, url in list(waiting.items()):
            try:
                with urlopen(url, timeout=3) as reply:
                    if reply.status == 200:
                        print(f"  {name}: siap")
                        del waiting[name]
            except (OSError, HTTPException):
                pass  # masih menyala
        time.sleep(2 if waiting else 0)
    if waiting:
        sys.exit(f"Belum siap: {', '.join(waiting)}. Lihat: docker compose logs {' '.join(waiting)}")


def n8n(*args: str) -> str:
    done = docker("compose", "exec", "-T", "n8n", "n8n", *args, capture_output=True, timeout=180)
    if done.returncode:
        sys.exit(f"n8n {args[0]} gagal:\n{done.stdout}{done.stderr}")
    return done.stdout


def install_workflows() -> None:
    present = n8n("list:workflow", "--onlyId").split()
    active = n8n("list:workflow", "--active=true", "--onlyId").split()
    for path in sorted(WORKFLOWS.glob("*.json")):
        flow = json.loads(path.read_text(encoding="utf-8"))
        if flow["id"] not in present:
            n8n("import:workflow", f"--input=/workflows/{path.name}")
            n8n("publish:workflow", f"--id={flow['id']}")
            state = "dipasang dan aktif"
        elif flow["id"] in active:
            state = "sudah aktif"
        else:
            state = "sudah ada, tetapi tidak aktif. Aktifkan dengan tombol Publish di n8n."
        print(f"  {flow['name']}: {state}")


def main() -> None:
    if ensure_password(ROOT / ".env"):
        print("POSTGRES_PASSWORD di .env diisi dengan nilai acak.")
    ensure_docker()
    ensure_port_free()
    prepare_images()
    start_containers()
    wait_until_healthy()
    print("Memasang workflow n8n...")
    install_workflows()
    print("\nSelesai. Jadwal harian berjalan pukul 09.00 WIB selama Docker Desktop terbuka.")
    print("  n8n      : http://localhost:5678 (pertama kali: buat akun pemilik)")
    print("  Dashboard: http://localhost:8000")
    print("  Berhenti : docker compose stop")
    if "--no-open" not in sys.argv:
        webbrowser.open("http://localhost:5678")


if __name__ == "__main__":
    main()
