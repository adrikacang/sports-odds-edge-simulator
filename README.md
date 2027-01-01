# Sports Odds Edge Simulator

Simulator untuk belajar dan meneliti apakah sebuah model bisa menemukan "edge" terhadap odds bandar pada EPL, Super League Indonesia, dan NBA.

**Mode simulasi saja.** Semua uang adalah modal virtual. Aplikasi tidak pernah memasang taruhan ke bandar mana pun. Model belum terbukti punya edge, jadi keluarannya bukan saran untuk bertaruh uang asli.

Penjelasan rumus (margin, Elo, Poisson + Dixon-Coles, regresi logistik, edge, Kelly, metrik evaluasi) ada di [docs/Panduan-Algoritma.docx](docs/Panduan-Algoritma.docx).

## Mulai cepat: daftar taruhan virtual (Excel)

Keluaran utama aplikasi adalah file Excel berisi tim yang dipilih dan jumlah taruhan virtualnya. Selesaikan dulu [Instalasi](#instalasi), lalu (PowerShell; di Linux ganti `.\.venv\Scripts\python.exe` dengan `.venv/bin/python`):

```powershell
# 1. Muat riwayat hasil dan jadwal (perlu internet)
.\.venv\Scripts\python.exe -m edge_sim refresh --league EPL

# 2. Buat daftar untuk laga 2 hari ke depan
.\.venv\Scripts\python.exe -m edge_sim picks --days 2
```

File disimpan di `data/picks/daftar-taruhan-virtual-<tanggal-jam>.xlsx` dengan tiga lembar:

| Lembar | Isi |
|---|---|
| `Pilihan` | Kickoff (WIB), tim yang dipilih, jumlah virtual (Rp), odds, potensi untung, peluang model, edge, status, alasan |
| `Isi Odds` | Laga yang belum punya odds (atau odds-nya kedaluwarsa); isi kolom kuning |
| `Dilewati` | Laga yang tidak masuk daftar beserta alasannya |

Tanpa `ODDS_API_KEY` (dan selalu untuk Super League, kecuali Anda mengonfigurasi Apify), daftar pertama biasanya kosong. Isi odds desimal di lembar `Isi Odds`, simpan, lalu baca kembali:

```powershell
.\.venv\Scripts\python.exe -m edge_sim picks --odds-file "data\picks\nama-file-yang-diisi.xlsx"
```

Opsi `picks`:

| Opsi | Fungsi |
|---|---|
| `--days N` | Rentang laga ke depan (default 2) |
| `--out file.xlsx` | Lokasi file keluaran |
| `--odds-file file.xlsx` | Impor odds dari lembar `Isi Odds`, lalu buat daftar baru |
| `--no-record` | Hanya usulan; taruhan virtual tidak dicatat |

**Perhatikan:** tanpa `--no-record`, pilihan langsung dicatat sebagai taruhan virtual di ledger (status `dicatat`). Daftar yang kosong adalah hasil yang wajar: tidak ada laga yang lolos aturan (edge minimal 4%, confidence minimal 0,6, dan batas risiko).

Lihat contoh formatnya di [contoh/contoh-daftar-taruhan-virtual.xlsx](contoh/contoh-daftar-taruhan-virtual.xlsx) (data sintetis, tim dan odds fiktif; dibuat oleh `scripts/make_example_excel.py`). Dari web, file yang sama bisa diunduh di `http://127.0.0.1:8000/api/picks.xlsx?days=2`; unduhan ini tidak mencatat apa pun.

## Instalasi

Butuh Python 3.11 atau lebih baru.

### Windows (PowerShell)

```powershell
cd "C:\Projek Betting Odds"
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env      # opsional, untuk API key
```

### Linux

```bash
cd /path/ke/proyek
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
cp .env.example .env
```

Alternatif tanpa memasang paket: `pip install -r requirements.txt`, lalu set `PYTHONPATH=src` (`$env:PYTHONPATH = "src"` di PowerShell). Jalankan perintah dari folder proyek, atau set `EDGE_SIM_HOME` ke folder yang berisi `config.yaml`.

## Halaman web

```powershell
.\.venv\Scripts\python.exe -m edge_sim web            # http://127.0.0.1:8000
.\.venv\Scripts\python.exe -m edge_sim web --port 8080
```

Dari halaman web Anda bisa menjalankan simulasi historis, memuat data liga, mencari berita, mengisi odds, memasang taruhan virtual, mengecek skor, mengambil closing odds, melihat akun, dan mengekspor data. Kontrak API ada di [docs/web-api.md](docs/web-api.md), dokumentasi interaktif di `/docs`.

Dashboard sedang dibangun ulang dengan React (sumber di `frontend/`, hasil build di `src/edge_sim/web/static`). Node.js hanya diperlukan untuk membangun ulang tampilan, tidak untuk menjalankan aplikasi. Nama tombol dapat berbeda antarversi.

### Simulator risiko

`POST /api/risk-sim` menjalankan simulasi Monte Carlo: stake dihitung dari peluang menurut model (`p_model`), sedangkan hasil laga diundi dari peluang sebenarnya (`p_true`). Gunanya melihat apa yang terjadi bila model terlalu percaya diri.

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/risk-sim -ContentType "application/json" `
  -Body '{"odds":2.1,"p_model":0.52,"p_true":0.47,"n_bets":500,"bets_per_day":3}'
```

## Backtest

```powershell
.\.venv\Scripts\python.exe -m edge_sim backtest
.\.venv\Scripts\python.exe -m edge_sim backtest --leagues EPL-SIM --soccer-model elo --no-news
```

Opsi: `--dataset`, `--leagues`, `--soccer-model poisson|elo|logistic`, `--basketball-model elo|logistic`, `--bankroll`, `--no-news`, `--start`, `--end` (format `YYYY-MM-DD`). Hasil (`report.md`, `summary.json`, `bets.csv`, `bankroll.png`, `calibration.png`) ada di `data/runs/bt-<tanggal-jam>/`.

Dataset `sample` bersifat **sintetis** (liga `EPL-SIM`, `ISL-SIM`, `NBA-SIM`). Hasilnya hanya menguji bahwa mekanismenya bekerja, bukan bukti edge. Pada konfigurasi default, ROI-nya negatif (sekitar -9,6%) dan vonisnya "belum ada bukti edge".

- Buat ulang data contoh (menimpa `data/sample`): `python -m edge_sim sample-data --seed 2027`.
- Dataset sendiri: taruh di `data/datasets/<nama>/`, lalu `backtest --dataset <nama>`.
  - `matches.csv`: `match_id,league,sport,kickoff_utc,home_team,away_team,home_score,away_score`
  - `odds.csv`: `match_id,bookmaker,kind,captured_at,home,draw,away` (`kind` = `decision` atau `closing`)
  - `news.csv` (opsional): `match_id,team,absent_players,impact,confidence,sources,as_of` (daftar dipisah `;`)
- Impor data historis nyata: `scripts/import_historical_odds.py` (`--download` mengunduh sekitar 44 MB). Baca dulu sumber, lisensi, dan asumsinya di kepala skrip.

## API key (`.env`)

Semua kunci opsional. Jangan commit `.env` atau menempelkan kunci di chat.

| Variabel | Kegunaan |
|---|---|
| `ODDS_API_KEY` | [The Odds API](https://the-odds-api.com/): odds dan skor EPL serta NBA |
| `BALLDONTLIE_API_KEY` | [balldontlie](https://www.balldontlie.io/): riwayat NBA |
| `THESPORTSDB_KEY` | Opsional untuk Super League; tanpa ini dipakai kunci publik `123` (belum ada di `.env.example`) |
| `APIFY_TOKEN` | Hanya bila memakai adapter Apify (atur juga `odds.apify.<LIGA>` di `config.yaml`) |
| `LLM_PROVIDER`, `LLM_MODEL` | `ollama`, `openai`, atau `none` |
| `OLLAMA_URL`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` | Alamat dan kunci LLM |
| `DATABASE_URL` | Kosong = SQLite `data/edge_sim.db`; Postgres: `postgresql+psycopg://...` |

## Alur paper trading

1. **Muat data liga:** `python -m edge_sim refresh [--league EPL|ISL|NBA]` atau tombol di web. Model butuh minimal 60 laga selesai; tim yang belum dikenal tidak dinilai.
2. **Isi odds:** otomatis (The Odds API) atau manual (lembar `Isi Odds` atau form web). Odds manual ditolak bila total peluang tersiratnya di luar 95%-130%, dan tidak bisa diisi setelah kickoff. Odds lebih tua dari 24 jam tidak dipakai.
3. **Pasang virtual:** `python -m edge_sim picks` atau tombol "Pasang taruhan virtual". Jumlah ditentukan mesin risiko, satu taruhan per laga.
4. **Closing odds** (sebelum kickoff, untuk menghitung CLV): `python -m edge_sim closing --window 90` atau "Ambil closing odds". Tanpa penyedia odds, isi manual lewat API saat web berjalan:
   ```powershell
   Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/odds -ContentType "application/json" `
     -Body '{"match_id":"<ID dari lembar Isi Odds atau web>","home":2.05,"draw":3.4,"away":3.6,"kind":"closing"}'
   ```
5. **Cek skor:** `python -m edge_sim check-scores` atau "Cek skor sekarang". Skor dari The Odds API hanya mencakup 3 hari ke belakang; selebihnya isi lewat "Simpan skor".

Untuk menjalankan semuanya sekali sehari: `python -m edge_sim daily` (muat data, cek skor, berita, keputusan virtual, dan tulis Excel). Closing odds tetap dijadwalkan terpisah.

```powershell
# Windows Task Scheduler, setiap hari pukul 09.00
schtasks /Create /SC DAILY /ST 09:00 /TN EdgeSimDaily /TR "cmd /c cd /d \`"C:\Projek Betting Odds\`" && .venv\Scripts\python.exe -m edge_sim daily"
```

```bash
# crontab Linux
0 9 * * * cd /path/ke/proyek && .venv/bin/python -m edge_sim daily
```

## Sumber data dan batasannya

Riwayat di-cache di `data/history/<LIGA>.json`. Bila sumber gagal, Anda bisa menaruh `data/history/<LIGA>.csv` berkolom `date,home_team,away_team,home_score,away_score`.

| Liga | Hasil dan jadwal | Odds | Batasan |
|---|---|---|---|
| EPL | GitHub `datasets/football-datasets` + API Fantasy Premier League; cadangan openfootball | The Odds API atau manual | Jam kickoff pada data riwayat diasumsikan 15.00 UTC |
| Super League (`ISL`) | TheSportsDB (liga 4790) | Manual (tidak ada di The Odds API) atau Apify | Maksimum 30 permintaan/menit; pemuatan pertama bisa beberapa menit |
| NBA | balldontlie (wajib `BALLDONTLIE_API_KEY`, gratis) atau CSV | The Odds API atau manual | 5 permintaan/menit; pemuatan pertama lambat |

Paket gratis The Odds API dihitung per kredit (1 kredit per region per market), jadi jangan memanggilnya terus-menerus; ada cache 10 menit. Batas dan ketentuan layanan pihak ketiga dapat berubah. Semua adapter hanya membaca data.

## News Agent dan hemat token

News Agent mencari info ketersediaan pemain. Dampaknya ke peluang dibatasi maksimal ±3 poin persen. LLM tidak menghitung odds, peluang, atau stake. Detail: [docs/news-agent.md](docs/news-agent.md).

Urutannya: data cedera terstruktur FPL (EPL, 0 token), lalu RSS yang disaring, baru LLM. Untuk menghemat:

- `LLM_PROVIDER=none` mematikan LLM; data terstruktur FPL tetap berjalan.
- Laga dilewati bila edge mustahil tercapai walau pergeseran maksimal, confidence rendah, atau belum ada odds.
- Batas default: 5 artikel, 1.200 karakter, 220 token keluaran, anggaran 30.000 token/hari, cache 6 jam, dan cache verdict.

Untuk LLM lokal, pasang [Ollama](https://ollama.com/) lalu `ollama pull qwen2.5:7b`. **Unduhannya beberapa gigabyte**, jadi jangan dilakukan dengan data seluler.

## Layanan API terpisah

Halaman web sudah cukup untuk pemakaian biasa. Layanan berikut dipakai untuk integrasi (misalnya n8n):

```powershell
.\.venv\Scripts\python.exe -m uvicorn edge_sim.web.app:app --port 8000
.\.venv\Scripts\python.exe -m uvicorn edge_sim.odds.service:app --port 8001
.\.venv\Scripts\python.exe -m uvicorn edge_sim.decision.api:app --port 8002
.\.venv\Scripts\python.exe -m uvicorn edge_sim.news.api:app --port 8003
```

| Port | Layanan | Endpoint |
|---|---|---|
| 8000 | Web | `/`, `/api/...` |
| 8001 | Odds | `GET /health`, `/odds`, `/news-targets`, `/candidates`; `POST /evaluate`, `/news`, `/closing-snapshot`, `/settle`, `/refresh` |
| 8002 | Keputusan | `GET /health`, `/account`; `POST /decide` |
| 8003 | Berita | `GET /health`; `POST /signals` |

Permintaan `POST` ke web, odds, dan keputusan harus `Content-Type: application/json`. Layanan tidak memakai autentikasi: biarkan di `127.0.0.1`. Layanan berita (8003) juga tidak memiliki pemeriksaan host/asal seperti tiga lainnya, jadi jangan dibuka ke jaringan.

<!-- BAGIAN-DOCKER-N8N -->

## MCP server (stdio)

```powershell
.\.venv\Scripts\python.exe -m edge_sim.news.mcp_server    # get_news_signal
.\.venv\Scripts\python.exe -m edge_sim.odds.mcp_server    # get_odds, compute_edge, get_candidates
```

Daftarkan di klien MCP dengan `command` = path penuh `python.exe` di `.venv`, `args` = `["-m", "edge_sim.odds.mcp_server"]`, dan `env` `EDGE_SIM_HOME` = folder proyek. Tidak ada alat untuk memasang taruhan.

## Menjalankan test

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Di Linux: `.venv/bin/python -m pytest`.

## Troubleshooting

| Gejala | Solusi |
|---|---|
| `No module named edge_sim` | Pasang paket (`pip install -e .`) atau set `PYTHONPATH=src` |
| `config.yaml` tidak ditemukan | Jalankan dari folder proyek atau set `EDGE_SIM_HOME` |
| Excel kosong | Lihat lembar `Dilewati`; muat data liga dan isi `Isi Odds` |
| "Odds tidak wajar" | Periksa angka desimal (mis. 1.85) dan urutan tuan rumah/seri/tamu |
| "Laga sudah dimulai" | Odds keputusan hanya bisa diisi sebelum kickoff |
| NBA tanpa data | Isi `BALLDONTLIE_API_KEY` atau impor CSV |
| Galat 429 / pemuatan lama | Batas laju sumber data; tunggu, jangan diulang terus |
| Port sudah dipakai | `python -m edge_sim web --port 8080` |
| Host ditolak | Set `EDGE_SIM_ALLOWED_HOSTS` (default `127.0.0.1,localhost,testserver`) |
| News Agent gagal menghubungi LLM | Pastikan Ollama berjalan dan model sudah diunduh, atau `LLM_PROVIDER=none` |
| Excel tidak bisa disimpan | Tutup file yang sedang terbuka atau pakai `--out` lain |

Log ada di folder `logs/`.

## Yang belum diuji

Jangan anggap hal berikut sudah terbukti bekerja:

- Panggilan nyata dengan API key (The Odds API, balldontlie, Apify).
- LLM nyata (Ollama maupun API kompatibel OpenAI).
- Postgres.
- Instalasi dan pemakaian di Linux.
- Docker dan n8n.
- Penjadwalan Task Scheduler/cron dan klien MCP pihak ketiga.
- Satu siklus paper trading penuh pada laga nyata (dari odds sampai skor dan CLV).
- Keuntungan model pada uang sungguhan. Tidak ada bukti edge.
