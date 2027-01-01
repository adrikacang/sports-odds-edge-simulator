"""Simpan satu kunci API ke .env lewat jendela kecil. Kuncinya tidak ditampilkan dan tidak dicatat di log.

    python scripts/set_key.py                        pilih layanannya di jendela
    python scripts/set_key.py BALLDONTLIE_API_KEY    layanan tertentu (untuk terminal tanpa layar)
"""

from __future__ import annotations

import json
import re
import sys
from getpass import getpass
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ENV = Path(__file__).resolve().parents[1] / ".env"
KEYS = {"ODDS_API_KEY": "The Odds API", "BALLDONTLIE_API_KEY": "balldontlie (NBA)",
        "PERPLEXITY_API_KEY": "Perplexity API (News Agent)"}
# Ikut diisi bersama kunci Perplexity, supaya News Agent langsung memakainya.
PERPLEXITY_LLM = {"LLM_PROVIDER": "perplexity", "LLM_MODEL": "perplexity/deepseek-v4.1-flash-1214"}


def write_env(env: Path, name: str, value: str) -> None:
    """Ganti baris `name=` di .env, atau tambahkan bila belum ada. Baris lain tidak diubah."""
    line = f"{name}={value}"
    text, found = re.subn(rf"(?m)^{name}=.*$", lambda _: line, env.read_text(encoding="utf-8-sig"), count=1)
    env.write_text(text if found else f"{text.rstrip()}\n{line}\n", encoding="utf-8")


def first_empty(env: Path) -> str:
    """Kunci pertama yang belum diisi, supaya jendelanya langsung menawarkan yang kurang."""
    text = env.read_text(encoding="utf-8-sig")
    return next((name for name in KEYS if not re.search(rf"(?m)^{name}=[^\S\n]*\S", text)), next(iter(KEYS)))


def ask(name: str) -> tuple[str, str]:
    """Nama variabel dan kunci yang ditempel pengguna; kunci kosong bila jendelanya ditutup."""
    try:
        import tkinter as tk
        from tkinter import ttk

        window = tk.Tk()
    except Exception:  # Linux tanpa tkinter atau tanpa layar
        return name, getpass(f"Tempel kunci {KEYS[name]}, lalu tekan Enter: ")
    answer = [(name, "")]

    def save(event=None) -> None:
        answer[0] = (list(KEYS)[service.current()], entry.get())
        window.destroy()

    window.title("Edge Sim: kunci API")
    window.attributes("-topmost", True)
    tk.Label(window, text="Pilih layanan, tempel kuncinya (Ctrl+V), lalu tekan Enter.").pack(padx=24, pady=(16, 8))
    service = ttk.Combobox(window, values=list(KEYS.values()), state="readonly", width=45)
    service.current(list(KEYS).index(name))
    service.pack(padx=24, pady=(0, 8))
    entry = tk.Entry(window, show="*", width=48)
    entry.pack(padx=24)
    tk.Button(window, text="Simpan", width=12, command=save).pack(pady=16)
    window.bind("<Return>", save)
    window.after(200, entry.focus_force)
    window.mainloop()
    return answer[0]


def check_odds_api(key: str) -> str:
    """Panggil daftar liga, yang tidak memakan kredit. Kunci yang ditolak tidak disimpan."""
    request = Request("https://api.the-odds-api.com/v4/sports", headers={"x-api-key": key})
    try:
        with urlopen(request, timeout=20) as reply:
            return f"Kuncinya berfungsi. Sisa kredit bulan ini: {reply.headers.get('x-requests-remaining', '?')}."
    except HTTPError as error:
        if error.code == 401:
            sys.exit("The Odds API menolak kunci ini, jadi tidak disimpan. Salin lagi dari email, lalu ulangi.")
        return f"Kuncinya belum bisa dicoba (HTTP {error.code})."
    except OSError:
        return "Kuncinya belum bisa dicoba karena tidak ada koneksi."


def check_balldontlie(key: str) -> str:
    """Panggil daftar tim (satu permintaan, termasuk paket gratis). Kunci yang ditolak tidak disimpan."""
    request = Request("https://api.balldontlie.io/v1/teams", headers={"Authorization": key, "User-Agent": "edge-sim"})
    try:
        with urlopen(request, timeout=20):
            return "Kuncinya berfungsi."
    except HTTPError as error:
        if error.code == 401:
            sys.exit("balldontlie menolak kunci ini, jadi tidak disimpan. "
                     "Salin lagi dari https://app.balldontlie.io, lalu ulangi.")
        return f"Kuncinya belum bisa dicoba (HTTP {error.code})."
    except OSError:
        return "Kuncinya belum bisa dicoba karena tidak ada koneksi."


def check_perplexity(key: str) -> str:
    """Minta satu jawaban sangat pendek (di bawah $0,0001), karena kunci yang sah pun ditolak bila kreditnya kosong."""
    body = {"model": PERPLEXITY_LLM["LLM_MODEL"], "messages": [{"role": "user", "content": "Reply: ok"}],
            "max_tokens": 16, "reasoning_effort": "none"}
    request = Request("https://api.perplexity.ai/orchestrator/v1/chat/completions", data=json.dumps(body).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30):
            return "Kuncinya berfungsi, dan News Agent sekarang memakai Perplexity API."
    except HTTPError as error:
        if b"insufficient_quota" in error.read():
            return ("Kuncinya sah, tetapi kredit API-nya kosong, jadi News Agent belum bisa memakainya. "
                    "Isi di https://console.perplexity.ai/project/billing (terpisah dari kredit Computer).")
        if error.code == 401:
            sys.exit("Perplexity menolak kunci ini, jadi tidak disimpan. "
                     "Salin lagi dari https://console.perplexity.ai, lalu ulangi.")
        return f"Kuncinya belum bisa dicoba (HTTP {error.code})."
    except OSError:
        return "Kuncinya belum bisa dicoba karena tidak ada koneksi."


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else first_empty(ENV)
    if name not in KEYS:
        sys.exit(f"Pilih salah satu: {', '.join(KEYS)}")
    name, key = ask(name)
    key = key.strip()
    if not re.fullmatch(r"[\w.-]{16,}", key):
        sys.exit("Tidak ada yang disimpan: isiannya kosong atau terpotong.")
    extra = {}
    note = ""
    if name == "ODDS_API_KEY":
        note = check_odds_api(key)
    elif name == "BALLDONTLIE_API_KEY":
        note = check_balldontlie(key)
    elif name == "PERPLEXITY_API_KEY":
        note, extra = check_perplexity(key), PERPLEXITY_LLM
    for setting, value in {name: key, **extra}.items():
        write_env(ENV, setting, value)
    print(f"{name} tersimpan di .env. {note}")
    print("Bila dashboard atau n8n sedang berjalan, jalankan ulang .bat-nya agar kunci ini terbaca.")


if __name__ == "__main__":
    main()
