# Sports Odds Edge Simulator

Simulator untuk belajar dan meneliti apakah sebuah model bisa menemukan "edge" terhadap odds bandar pada EPL, EFL Championship, La Liga, Super League Indonesia, NBA, dan Liga Champions UEFA. Untuk Liga Champions ada juga prediksi juara beserta odds wajarnya.

**Mode simulasi saja.** Semua uang adalah modal virtual. Aplikasi tidak pernah memasang taruhan ke bandar mana pun. Pada uji data nyata, model bawaan **rugi** (lihat di bawah), jadi keluarannya bukan saran untuk bertaruh uang asli.

Penjelasan rumus (margin, Elo, Poisson + Dixon-Coles, regresi logistik, edge, Kelly, metrik evaluasi) ada di [docs/Panduan-Algoritma.docx](docs/Panduan-Algoritma.docx).

## Hasil uji pada data nyata

| Data (closing odds) | Model bawaan | ROI taruhan datar | Brier model / odds pasar |
|---|---|---|---|
| EPL 2005-2015, 3.516 laga | Poisson | -16,0% | 0,575 / 0,563 |
| Championship 2005-2015, 5.198 laga | Poisson | -7,3% | 0,640 / 0,632 |
| La Liga 2005-2015, 3.558 laga | Poisson | -15,3% | 0,588 / 0,572 |
| NBA 2011-2022, 13.819 laga | Elo | -3,7% | 0,431 / 0,409 |
| Liga Champions 2007-2015, 1.000 laga | Poisson antarliga | -13,6% | 0,549 / 0,537 |

Taruhan datar berarti 1 unit per pilihan, jadi angkanya tidak bergantung pada aturan modal. Brier lebih kecil lebih baik. Tidak ada bukti edge: selisih model terhadap pasar yang tampak seperti edge ternyata kesalahan model.

Makin besar edge-nya, makin mencurigakan: pilihan sepak bola dengan edge di atas 50% rugi 51,3%. Karena itu laga dengan edge di atas 20% sekarang dilewati (`max_edge`). Tabel di atas belum memakai batas ini; dengan batas itu ROI-nya menjadi EPL -12,0%, Championship -4,3%, La Liga -8,9%, dan NBA -4,4%. Kerugian sepak bola mengecil, tetapi tetap rugi.

Dengan aturan sekarang (modal Rp1.000.000, maksimum 10% per taruhan dan 20% per hari, edge 4-20%), rata-rata modal yang tersisa di akhir musim adalah Rp788.390 dan 6 dari 41 musim data nyata berakhir untung. Tanpa batas edge, rata-ratanya Rp565.167. Ulangi dengan `python scripts/compare_limits.py`. Rincian, sumber data, dan keterbatasannya ada di [docs/validasi-data-asli.md](docs/validasi-data-asli.md).

## Mulai cepat: daftar taruhan virtual (Excel)

Keluaran utama aplikasi adalah file Excel berisi tim yang dipilih dan jumlah taruhan virtualnya. Butuh Python 3.11 atau lebih baru dan internet.

```bash
git clone https://github.com/adrikacang/sports-odds-edge-simulator.git
cd sports-odds-edge-simulator
```

| Keperluan | Windows (dobel-klik) | Linux |
|---|---|---|
| Buat Excel | `buat_excel.bat` | `sh buat_excel.sh` |
| Baca odds yang sudah diisi | seret file Excel ke `buat_excel.bat` | `sh buat_excel.sh berkas.xlsx` |
| Isi kunci API | `isi_kunci.bat` | `sh isi_kunci.sh` |
| Dashboard web | `jalankan_web.bat` | `sh jalankan_web.sh` |
| Penjadwal otomatis n8n (Docker) | `jalankan_n8n.bat` | `sh jalankan_n8n.sh` |
| [Pindah ke PC lain](#pindah-ke-pc-lain) | `pindah_pc.bat` | `sh pindah_pc.sh` |

Penyiapan (`siapkan.bat` / `siapkan.sh`) dipanggil otomatis: membuat `.venv`, memasang paket, dan menyalin `.env.example` ke `.env`.

`buat_excel` memperbarui data liga sendiri bila kosong atau lebih dari 12 jam. Di PC baru, pemuatan pertama sekitar 35 menit karena TheSportsDB membatasi laju permintaan (sekitar 20 menit di antaranya untuk Liga Champions dan liga pendukungnya); progresnya tersimpan bila terputus. NBA butuh `BALLDONTLIE_API_KEY` gratis di `.env`, atau berkas `data/history/NBA.csv`.

Excel terbuka otomatis dan tersimpan di `data/picks/daftar-taruhan-virtual-<tanggal-jam>.xlsx` dengan empat lembar:

| Lembar | Isi |
|---|---|
| `Pilihan` | Kickoff (WIB), tim yang dipilih, jumlah virtual (Rp), odds, potensi untung, peluang model, edge, status, alasan |
| `Juara UCL` | Peluang juara tiap klub Liga Champions dan odds wajarnya; isi odds juara dari bandar di kolom kuning untuk melihat edge-nya |
| `Isi Odds` | Laga yang belum punya odds (atau odds-nya kedaluwarsa); isi kolom kuning |
| `Dilewati` | Laga yang tidak masuk daftar beserta alasannya |

Tanpa `ODDS_API_KEY` (dan selalu untuk Super League, kecuali Anda mengonfigurasi Apify), daftar pertama biasanya kosong. Isi odds desimal di lembar `Isi Odds`, simpan, lalu seret file itu ke `buat_excel.bat` atau:

```powershell
.\.venv\Scripts\python.exe -m edge_sim picks --odds-file "data\picks\nama-file-yang-diisi.xlsx" --open
```

Lembar `Isi Odds` hanya berisi laga dalam rentang `--days`. Bila kosong, mungkin memang belum ada jadwal dekat: per 1 Januari 2027, laga Super League berikutnya pada data TheSportsDB yang termuat adalah 14 Januari 2027.

Opsi `picks`:

| Opsi | Fungsi |
|---|---|
| `--days N` | Rentang laga ke depan (default 2) |
| `--out file.xlsx` | Lokasi file keluaran |
| `--odds-file file.xlsx` | Impor odds dari lembar `Isi Odds`, lalu buat daftar baru |
| `--no-record` | Hanya usulan; taruhan virtual tidak dicatat |
| `--open` | Buka Excel setelah dibuat |

**Perhatikan:** tanpa `--no-record`, pilihan langsung dicatat sebagai taruhan virtual di ledger (status `dicatat`, lalu `menunggu hasil` setelah laga mulai). Daftar yang kosong adalah hasil yang wajar: tidak ada laga yang lolos aturan (edge 4-20%, confidence minimal 0,6, sentimen berita, dan batas risiko).

**Mengganti modal atau batas taruhan** (sekarang modal Rp1.000.000, minimum Rp5.000 dan maksimum 10% modal per taruhan, 20% per hari): ubah `initial_bankroll`, `min_stake`, `max_stake_pct`, `max_daily_exposure_pct`, atau `max_edge` di `config.yaml`, lalu jalankan ulang dashboard atau n8n. Bila modalnya berubah, pilih juga **Reset akun** di tab Cek Skor; akun lama diarsipkan dan tetap bisa dilihat di tab Analytics.

- Nilai sekarang juga batas keras di `src/edge_sim/common/config.py`: config bisa memperketatnya, tidak bisa melonggarkannya. Kecuali `max_edge` (sekarang 20%), yang bisa diubah bebas atau dimatikan dengan `null`.
- Stop-loss harian 5% hanya menahan taruhan baru setelah kerugiannya tercatat, jadi satu hari buruk bisa menghabiskan sekitar 20% modal.
- Taruhan yang hitungannya di bawah minimum dilewati, bukan dinaikkan, karena itu berarti bertaruh lebih besar daripada anjuran Kelly.
- `min_stake` harus jauh di bawah 10% modal; bila tidak, hampir semua taruhan dilewati.

Lihat contoh formatnya di [contoh/contoh-daftar-taruhan-virtual.xlsx](contoh/contoh-daftar-taruhan-virtual.xlsx) (data sintetis, tim dan odds fiktif; dibuat oleh `scripts/make_example_excel.py`). Dari web, file yang sama bisa diunduh di `http://127.0.0.1:8000/api/picks.xlsx?days=2`; unduhan ini tidak mencatat apa pun.

## Liga Champions dan prediksi juara

```powershell
.\.venv\Scripts\python.exe -m edge_sim champion          # 15 favorit; tambah --all untuk 36 klub
```

Hasil yang sama ada di tab **Juara UCL** pada dashboard dan di lembar `Juara UCL` pada Excel.

- **Model antarliga.** Laga domestik hanya membandingkan klub senegara. Karena itu Liga Champions memakai model Poisson tersendiri: kekuatan negara ditambah selisih klub terhadap negaranya, dilatih dengan hasil sembilan liga domestik dan tiga kompetisi UEFA (`strength_leagues` di `config.yaml`).
- **Simulasi.** 20.000 skenario sisa turnamen menurut [peraturan UEFA 2026/27](https://documents.uefa.com/r/Regulations-of-the-UEFA-Champions-League-2026/27): sisa fase liga, playoff, bagan tetap, dua leg, perpanjangan waktu, penalti, dan final di tempat netral. Hasil dan undian yang sudah ada dipakai apa adanya.
- **Odds wajar** = 1 / peluang juara. The Odds API tidak menyediakan odds juara untuk kompetisi ini, jadi pembandingnya diisi manual di kolom kuning Excel.
- **Skor 90 menit.** Pasar 1X2 dinilai pada menit ke-90. Saat mengisi skor babak gugur secara manual, jangan masukkan gol perpanjangan waktu atau penalti.
- **Yang tidak diperhitungkan:** cedera, transfer, dan rotasi pemain. Sisi bagan perempat final diacak sampai jadwalnya diketahui, dan adu penalti dianggap 50:50.

Liga pendukung disegarkan tiap 3 hari. Hapus blok `UCL` di `config.yaml` bila Anda tidak memerlukannya.

## Instalasi manual

Skrip di atas sudah cukup untuk pemakaian biasa. Langkah manual di bawah ini juga memasang alat test.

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
.\.venv\Scripts\python.exe -m edge_sim web --open     # http://127.0.0.1:8000
.\.venv\Scripts\python.exe -m edge_sim web --port 8080
```

Dashboard memiliki tab **Ringkasan** (bankroll, batas risiko, skor langsung), **Analytics** (riwayat dan kinerja), **Simulasi** (backtest), **Laga Mendatang** (muat data, berita, odds, taruhan virtual), **Juara UCL** (prediksi juara Liga Champions), **Cek Skor** (skor, closing odds, akun, ekspor CSV), dan **Risiko**. Tombol di kanan atas mengganti mode terang dan malam; sebelum dipilih, tampilannya mengikuti setelan Windows. Kontrak API ada di [docs/web-api.md](docs/web-api.md), dokumentasi interaktif di `/docs`.

Dashboard dibuat dengan React. Sumbernya di `frontend/`, dan hasil build sudah ikut di `src/edge_sim/web/static`, jadi Node.js tidak diperlukan untuk menjalankan aplikasi. Untuk membangun ulang (Node 20.19+ atau 22.12+):

```bash
cd frontend
npm ci
npm run build    # menimpa src/edge_sim/web/static
npm run dev      # pengembangan; /api diteruskan ke 127.0.0.1:8000
```

Tanpa Node.js, build bisa lewat Docker (PowerShell, dari folder proyek):

```powershell
docker run --rm -v "${PWD}\frontend:/app/frontend" -v "${PWD}\src\edge_sim\web:/app/src/edge_sim/web" `
  -v edgesim_frontend_modules:/app/frontend/node_modules -w /app/frontend `
  node:22-alpine sh -c "npm ci && npx vite build"
```

Font halamannya Plus Jakarta Sans, berlisensi SIL OFL 1.1 ([lisensi](frontend/src/fonts/OFL.txt)).

Hasil build disalin ke dalam image Docker. Bila dashboard dijalankan lewat n8n, jalankan `jalankan_n8n.bat` sekali lagi setelah kodenya berubah.

### Skor langsung dan hitung mundur

Di tab Ringkasan dan Cek Skor, tiap taruhan yang menunggu hasil menampilkan hitung mundur ke kickoff. Setelah laganya mulai, di antara nama kedua tim muncul skornya, disertai menit laga (NBA: kuarter) dan hasil taruhan bila laga berakhir saat itu.

- Halamannya memanggil `/api/live` sendiri tiap menit, hanya selama ada laga yang berjalan dan tab browsernya terlihat. Tidak lewat n8n, dan tidak memakai kredit The Odds API.
- Sumbernya sama dengan riwayat laga: Fantasy Premier League untuk EPL (menit resmi), balldontlie untuk NBA (kuarter), dan TheSportsDB untuk liga lain. TheSportsDB gratis hanya menyebut babaknya, jadi menitnya perkiraan dan ditandai ±.
- Skornya bisa terlambat beberapa menit dan hanya untuk ditampilkan. Taruhan baru dinilai lewat "Cek skor sekarang" atau jadwal harian.

### Analytics

Riwayat seluruh taruhan virtual, termasuk akun yang sudah diarsipkan: grafik bankroll, hasil per hari, rincian menurut asal taruhan, liga, pilihan, dan besar odds, serta tabel yang bisa disaring dan diekspor ke CSV. Halaman ini juga menjelaskan cara membaca CLV dan ROI. Di bawah 200 taruhan selesai, halamannya mengingatkan bahwa sampelnya terlalu kecil untuk disimpulkan.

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

Dataset `sample` bersifat **sintetis** (liga `EPL-SIM`, `ISL-SIM`, `NBA-SIM`). Hasilnya hanya menguji bahwa mekanismenya bekerja, bukan bukti edge. Pada konfigurasi default, ROI-nya negatif dan vonisnya "belum ada bukti edge".

- Buat ulang data contoh (menimpa `data/sample`): `python -m edge_sim sample-data --seed 2027`.
- Dataset sendiri: taruh di `data/datasets/<nama>/`, lalu `backtest --dataset <nama>`.
  - `matches.csv`: `match_id,league,sport,kickoff_utc,home_team,away_team,home_score,away_score`
  - `odds.csv`: `match_id,bookmaker,kind,captured_at,home,draw,away` (`kind` = `decision` atau `closing`)
  - `news.csv` (opsional): `match_id,team,absent_players,impact,confidence,sources,as_of` (daftar dipisah `;`)
- Impor data historis nyata: `scripts/import_historical_odds.py` (`--download` mengunduh sekitar 44 MB). Baca dulu sumber, lisensi, dan asumsinya di kepala skrip.

## API key (`.env`)

Semua kunci opsional. Jangan commit `.env` atau menempelkan kunci di chat. Cara termudah mengisi tiga kunci pertama adalah `isi_kunci.bat`: tempel kuncinya di jendela yang muncul. Kunci The Odds API langsung dicoba tanpa memakan kredit; kunci Perplexity dicoba dengan satu jawaban pendek (di bawah $0,0001).

| Variabel | Kegunaan |
|---|---|
| `ODDS_API_KEY` | [The Odds API](https://the-odds-api.com/): odds dan skor EPL, Championship, La Liga, NBA, serta Liga Champions |
| `BALLDONTLIE_API_KEY` | [balldontlie](https://www.balldontlie.io/): riwayat dan jadwal NBA. Paket gratis cukup, dan webhook tidak perlu didaftarkan |
| `PERPLEXITY_API_KEY` | [Perplexity API](https://docs.perplexity.ai/docs/getting-started/quickstart): berita dan LLM untuk News Agent. `isi_kunci.bat` sekaligus mengisi `LLM_PROVIDER` dan `LLM_MODEL` |
| `THESPORTSDB_KEY` | Opsional untuk Championship, La Liga, Super League, dan Liga Champions; kosong = kunci publik `123` |
| `POSTGRES_PASSWORD` | Wajib hanya untuk Docker (huruf dan angka saja) |
| `DOCKER_OLLAMA_URL` | Docker memakai Ollama di PC: `http://host.docker.internal:11434` |
| `APIFY_TOKEN` | Hanya bila memakai adapter Apify (atur juga `odds.apify.<LIGA>` di `config.yaml`; pakai `odds_format: american` bila actor mengirim +145 / -175) |
| `LLM_PROVIDER`, `LLM_MODEL` | `ollama`, `perplexity`, `openai`, atau `none` |
| `OLLAMA_URL`, `OPENAI_BASE_URL`, `OPENAI_API_KEY` | Alamat dan kunci LLM |
| `DATABASE_URL` | Kosong = SQLite `data/edge_sim.db`; Postgres: `postgresql+psycopg://...` |

## Alur paper trading

1. **Muat data liga:** `python -m edge_sim refresh [--league EPL|CHAMPIONSHIP|LALIGA|ISL|NBA|UCL]` atau tombol di web. Model butuh minimal 60 laga selesai; tim yang belum dikenal tidak dinilai.
2. **Isi odds:** otomatis (The Odds API) atau manual (lembar `Isi Odds` atau form web). Odds manual ditolak bila total peluang tersiratnya di luar 95%-130%, dan tidak bisa diisi setelah kickoff. Odds lebih tua dari 24 jam tidak dipakai.
3. **Pasang virtual**, satu taruhan per laga:
   - **Ikut model:** `python -m edge_sim picks`, atau tombol "Pasang taruhan virtual" di web. Jumlahnya ditentukan mesin risiko.
   - **Pilihan sendiri:** di halaman Laga Mendatang, centang hasil yang Anda mau pada tabel laga, isi jumlahnya, lalu pasang. Aturan edge dan Kelly tidak berlaku, tetapi batas modal tetap (minimum Rp5.000, 10% per taruhan, 20% per hari, stop-loss). Taruhan ini diberi label manual dan hasilnya dihitung terpisah dari model.
4. **Closing odds** (sebelum kickoff, untuk menghitung CLV): `python -m edge_sim closing --window 90` atau "Ambil closing odds". Tanpa penyedia odds, isi manual lewat API saat web berjalan:
   ```powershell
   Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/odds -ContentType "application/json" `
     -Body '{"match_id":"<ID dari lembar Isi Odds atau web>","home":2.05,"draw":3.4,"away":3.6,"kind":"closing"}'
   ```
5. **Cek skor:** `python -m edge_sim check-scores` atau "Cek skor sekarang". Skor dari The Odds API hanya mencakup 3 hari ke belakang; selebihnya isi lewat "Simpan skor".

Untuk menjalankan semuanya sekali sehari: `python -m edge_sim daily` (muat data, cek skor, berita, keputusan virtual, dan tulis Excel). Closing odds tetap dijadwalkan terpisah.

```powershell
# Windows Task Scheduler, setiap hari pukul 09.00. Jalankan dari folder proyek.
# StartWhenAvailable: bila PC mati pada jam itu, tugasnya menyusul setelah PC menyala.
$aksi = New-ScheduledTaskAction -Execute "$PWD\.venv\Scripts\python.exe" -Argument "-m edge_sim daily" -WorkingDirectory "$PWD"
$jadwal = New-ScheduledTaskTrigger -Daily -At "09:00"
$opsi = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName EdgeSimDaily -Action $aksi -Trigger $jadwal -Settings $opsi
# Menghapusnya: Unregister-ScheduledTask -TaskName EdgeSimDaily
```

```bash
# crontab Linux
0 9 * * * cd /path/ke/proyek && .venv/bin/python -m edge_sim daily
```

## Sumber data dan batasannya

Riwayat di-cache di `data/history/<LIGA>.json`. Bila sumber gagal, Anda bisa menaruh `data/history/<LIGA>.csv` berkolom `date,home_team,away_team,home_score,away_score`.

| Liga | Hasil dan jadwal | Odds | Batasan |
|---|---|---|---|
| EPL | openfootball `football.json` (CC0, musim lalu) + API Fantasy Premier League (musim berjalan); cadangan TheSportsDB | The Odds API atau manual | - |
| EFL Championship (`CHAMPIONSHIP`) | openfootball (musim lalu) + TheSportsDB liga 4329 (musim berjalan) | The Odds API atau manual | Batas laju TheSportsDB; play-off belum masuk jadwal |
| La Liga (`LALIGA`) | openfootball (musim lalu) + TheSportsDB liga 4335 (musim berjalan) | The Odds API atau manual | Batas laju TheSportsDB; berita berbahasa Inggris saja |
| Super League (`ISL`) | TheSportsDB (liga 4790) | Manual (tidak ada di The Odds API) atau Apify | Batas laju TheSportsDB |
| NBA | balldontlie (wajib `BALLDONTLIE_API_KEY`, gratis) atau CSV | The Odds API atau manual | 5 permintaan/menit; pemuatan pertama sekitar 6 menit |
| Liga Champions (`UCL`) | openfootball [`champions-league`](https://github.com/openfootball/champions-league) (CC0, musim lalu) + TheSportsDB liga 4480 (musim berjalan) | The Odds API atau manual (1X2 per laga); odds juara manual | Skor babak gugur diubah ke menit ke-90; bila tidak bisa dipastikan, isi manual |
| Liga pendukung UCL | openfootball (musim lalu) + TheSportsDB (musim berjalan): Serie A, Bundesliga, Ligue 1, Portugal, Belanda, Belgia, Turki, Liga Europa, Liga Konferensi | Tidak ada | Hanya untuk mengukur kekuatan klub |

Model NBA tidak tahu pemain yang cedera atau diistirahatkan, dan berita hanya boleh menggeser peluang 3 poin persen. Pada 2 Januari 2027, misalnya, model memberi Houston 64% dan pasar 86% karena banyak pemain Dallas absen. Jadi edge NBA yang besar sering berarti pasar tahu sesuatu yang tidak diketahui model.

TheSportsDB menulis batas 30 permintaan per menit, tetapi pada 1 Januari 2027 permintaan ke-13 dalam semenit sudah ditolak selama 2 menit. Karena itu aplikasi meminta tiap 5,5 detik dan hanya memperbarui ronde yang dekat setiap hari. Laga yang ditunda tidak ditampilkan sampai sumbernya memberi tanggal baru.

**Menambah liga sepak bola lain:** salin blok `LALIGA` di `config.yaml`, ganti kode, nama, `odds_api_key`, `thesportsdb_id`, `openfootball`, dan zona waktunya, lalu jalankan `refresh --league KODE`. Bila nama tim berbeda antar sumber, tambahkan aliasnya di `src/edge_sim/common/teams.py`.

Paket gratis The Odds API dihitung per kredit (1 kredit per region per market), jadi jangan memanggilnya terus-menerus; ada cache 10 menit, dan liga tanpa laga dalam rentang yang diminta dilewati. Batas dan ketentuan layanan pihak ketiga dapat berubah. Semua adapter hanya membaca data.

## News Agent dan hemat token

News Agent mencari info ketersediaan pemain. Dampaknya ke peluang dibatasi maksimal ±3 poin persen. LLM tidak menghitung odds, peluang, atau stake. Detail: [docs/news-agent.md](docs/news-agent.md).

Urutannya: data cedera terstruktur FPL (EPL, 0 token), lalu RSS dan pencarian berita yang disaring, baru LLM. Untuk menghemat:

- `LLM_PROVIDER=none` mematikan LLM; data terstruktur FPL tetap berjalan.
- Laga dilewati bila edge mustahil tercapai walau pergeseran maksimal, confidence rendah, atau belum ada odds.
- Batas default: 5 artikel, 1.200 karakter, 220 token keluaran, anggaran 30.000 token/hari, 60 pencarian/hari, cache 6 jam, dan cache verdict.

**Perplexity API** (`LLM_PROVIDER=perplexity`) adalah pilihan yang paling berguna, karena ikut mencari beritanya. Pada 2 Januari 2027, RSS saja tidak memuat kabar cedera untuk satu pun dari 20 tim La Liga yang akan bertanding. Biayanya:

- Pencarian: [$1 per 1.000 permintaan dengan mode cepat](https://docs.perplexity.ai/docs/getting-started/pricing), satu permintaan per tim. Batas 60 per hari (`max_searches_per_day`) berarti paling banyak $0,06 per hari.
- LLM: `perplexity/deepseek-v4.1-flash-1214`, [$0,30 per 1 juta token masukan dan $1,20 per 1 juta token keluaran](https://docs.perplexity.ai/docs/orchestrator/models). Anggaran 30.000 token per hari berarti paling banyak $0,036 per hari.
- Kredit API dibeli di [halaman penagihan](https://console.perplexity.ai/project/billing), [terpisah dari kredit Computer](https://www.perplexity.ai/help-center/en/articles/10354847-api-payment-and-billing) dan dari langganan. [Kredit gratis pendaftaran saja tidak membuka LLM-nya](https://docs.perplexity.ai/docs/getting-started/projects).

### Validasi sentimen

Taruhan model yang sudah lolos semua aturan lain dicek sekali lagi. [Model keputusan Perplexity](https://docs.perplexity.ai/docs/decisions/decisions) membaca berita terbaru kedua tim dan memberi nilai -2 (jauh lebih lemah dari biasanya) sampai +2. Bila nilai tim yang dipilih 1,0 atau lebih di bawah lawannya, taruhannya ditolak. Nilai bagus tidak menaikkan jumlah taruhan, dan odds maupun peluang tidak dikirim ke sana.

- **Manfaatnya belum terbukti.** Pada 368 laga Desember 2026, tim yang beritanya jauh lebih buruk menang 33,9%, sedangkan model memperkirakan 38,2%. Beda sebesar itu masih bisa kebetulan ([rincian](docs/validasi-data-asli.md#sentimen-berita-desember-2026)). Tab Ringkasan mencatat hasil taruhan yang ditolak, supaya terlihat apakah penolakannya tepat.
- Pilihan seri dan taruhan manual tidak disaring.
- Biayanya sekitar $0,001 per laga, hampir semuanya untuk satu pencarian berita. Paling banyak 30 laga per hari.
- Tanpa `PERPLEXITY_API_KEY`, atau bila API-nya gagal, taruhan tetap dicatat dengan catatan "sentimen berita belum dicek".

Atur atau matikan di blok `sentiment` pada `config.yaml`.

### LLM lokal

Pasang [Ollama](https://ollama.com/) lalu `ollama pull qwen2.5:7b`. **Unduhannya sekitar 4,7 GB** ([halaman model Ollama](https://ollama.com/library/qwen2.5:7b)), jadi jangan dilakukan dengan data seluler.

## Layanan API terpisah

Halaman web sudah cukup untuk pemakaian biasa. Layanan berikut dipakai untuk integrasi (misalnya n8n); Docker Compose menjalankannya sekaligus:

```powershell
.\.venv\Scripts\python.exe -m uvicorn edge_sim.web.app:app --port 8000
.\.venv\Scripts\python.exe -m uvicorn edge_sim.odds.service:app --port 8001
.\.venv\Scripts\python.exe -m uvicorn edge_sim.decision.api:app --port 8002
.\.venv\Scripts\python.exe -m uvicorn edge_sim.news.api:app --port 8003
```

| Port | Layanan | Endpoint |
|---|---|---|
| 8000 | Web | `/`, `/api/...` |
| 8001 | Odds | `GET /health`, `/odds`, `/news-targets`, `/candidates`, `/picks.xlsx?days=2` (unduh, tidak mencatat); `POST /evaluate`, `/news`, `/sentiment`, `/closing-snapshot`, `/settle`, `/refresh`, `/picks` (tulis ke `data/picks`; isi `{"days":2,"record":false}`) |
| 8002 | Keputusan | `GET /health`, `/account`; `POST /decide` |
| 8003 | Berita | `GET /health`; `POST /signals` |

Semua layanan memeriksa Host dan asal permintaan, dan `POST` harus `Content-Type: application/json`. Tidak ada autentikasi, jadi biarkan di `127.0.0.1`.

## Docker (opsional)

`docker-compose.yml` menjalankan Postgres 17 (`db`), web (8000), odds (8001), decision (8002), news (8003), n8n (5678, image `n8nio/n8n:3.7.9`), dan Ollama (11434, profil `llm`). Semua port yang dibuka hanya di `127.0.0.1`.

**Ledger Docker (Postgres) terpisah dari ledger SQLite** yang dipakai `buat_excel` dan CLI. Taruhan virtual di satu sisi tidak muncul di sisi lain. Folder `data/` (riwayat, Excel) dipakai bersama.

1. Tutup `jalankan_web`, karena keduanya memakai port 8000.
2. Jalankan `jalankan_n8n.bat` (Linux: `sh jalankan_n8n.sh`). Skrip ini mengisi `POSTGRES_PASSWORD` dengan nilai acak bila kosong, membuka Docker Desktop, menyalakan semua layanan, lalu mengimpor dan mem-publish kedua workflow. Pertama kali mengunduh sekitar 0,5 GB.
3. Hentikan dengan `docker compose stop`. `docker compose down` juga menghapus kontainernya tetapi data tetap ada; `down -v` menghapus data.

Tanpa skrip: isi `POSTGRES_PASSWORD` di `.env` (huruf dan angka saja), lalu `docker compose up -d --build`.

Di Windows, Docker Desktop dengan mesin Docker VMM [butuh fitur "Windows Hypervisor Platform" dan "Virtual Machine Platform" serta memori minimal 4 GB](https://docs.docker.com/desktop/features/vmm/). Nyalakan keduanya di "Turn Windows features on or off", lalu pilih **Update and restart**. Restart biasa bisa menunda pemasangan fiturnya.

Jawab **Yes** bila Docker Desktop meminta izin berbagi folder proyek (`config.yaml`, `data`, `logs`, `reports`, `n8n\workflows`).

Untuk LLM, pilih salah satu (unduhan model sekitar 4,7 GB, belum termasuk image Docker):

```bash
# Ollama di Docker
docker compose --profile llm up -d --build
docker compose exec ollama ollama pull qwen2.5:7b
```

Atau pakai Ollama yang terpasang di PC dengan mengisi `DOCKER_OLLAMA_URL=http://host.docker.internal:11434` di `.env`.

## n8n (opsional)

n8n hanya untuk penjadwalan otomatis; tanpa Docker, `buat_excel` atau `python -m edge_sim daily` memakai alur yang sama. Sejak n8n 3.0, [instalasi sendiri harus berbasis Docker](https://docs.n8n.io/changelog/v30-breaking-changes).

| | n8n | Task Scheduler / cron |
|---|---|---|
| Syarat | Docker Desktop terbuka; semua kontainer memakai sekitar 1,2 GB memori, 0,7 GB di antaranya n8n | Tidak ada |
| Melihat proses | Tiap langkah dan riwayatnya tampak di browser | Hanya log |
| Mengulang langkah yang gagal | Bisa otomatis per langkah | Seluruh perintah dijalankan ulang |
| Menambah Telegram, email, atau Google Sheets | Tambah node, tanpa kode | Menulis kode |
| Ledger | Postgres di Docker | SQLite `data/edge_sim.db` |

Bila yang Anda butuhkan hanya Excel harian di satu PC, Task Scheduler sudah cukup. Pilih salah satu, karena ledger-nya terpisah.

1. Jalankan `jalankan_n8n.bat`. Kedua workflow langsung terpasang dan aktif. Bila versi di n8n sudah ketinggalan, Anda ditanya dulu sebelum diganti.
2. Buka `http://localhost:5678` dan buat akun pemilik (disimpan di PC Anda).
3. Untuk menjalankan alur harian di luar jadwal (misalnya saat data liga masih kosong), buka workflow harian lalu klik **Execute workflow** dengan pemicu `Jalankan sekarang`.
4. Lihat hasilnya di `http://localhost:8000`. Jangan pakai `buat_excel` bersamaan, karena taruhannya tercatat di ledger yang terpisah.

Jadwal hanya berjalan saat PC menyala, tidak dalam mode tidur, dan Docker Desktop terbuka. Hitung mundur ke jadwal berikutnya ada di tab Ringkasan, yang juga memberi tahu bila n8n sedang mati. Untuk mengganti jamnya, ubah node `Jadwal harian 09.00` di n8n dan `app.daily_run` di `config.yaml`. Bila pukul 09.00 terlewat, alurnya menyusul sekali, sekitar satu menit setelah n8n menyala ([kebijakan misfire](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.scheduletrigger) di node `Jadwal harian 09.00`), dan hanya memproses laga yang belum mulai. Agar Docker Desktop terbuka otomatis, centang Docker Desktop > Settings > General > "Start Docker Desktop when you sign in to your computer".

Memasang workflow tanpa skrip:

```bash
docker compose exec n8n n8n import:workflow --separate --input=/workflows
docker compose exec n8n n8n publish:workflow --id=edgeSimDaily0001
docker compose exec n8n n8n publish:workflow --id=edgeSimManual001
```

Setelah berkas di `n8n/workflows` berubah (misalnya sesudah `git pull`), jalankan `jalankan_n8n.bat` dan jawab `y`, atau jalankan lagi ketiga perintah itu. n8n yang sedang berjalan [menerapkan publish tanpa restart](https://docs.n8n.io/hosting/cli-commands/).

| Workflow | Kapan | Yang dilakukan |
|---|---|---|
| Harian | 09.00 WIB (menyusul bila terlewat), atau kapan saja lewat `Jalankan sekarang` | Langkah 1-10 di bawah |
| Closing odds (dalam workflow harian) | Tiap 30 menit | Memanggil penyedia odds hanya bila ada taruhan pending yang mulai dalam 90 menit; tidak otomatis untuk liga tanpa penyedia |
| Webhook untuk program lain | Saat URL-nya dipanggil | Langkah 2-9 (tanpa memuat data liga); balasannya file Excel. Tidak perlu diklik di n8n |

n8n tidak menghitung apa pun. Tiap node hanya memanggil layanan dan meneruskan hasilnya ke node berikutnya. Semua liga di `config.yaml` ikut diproses, jadi menambah liga tidak mengubah workflow.

| Langkah | Node | Yang terjadi | Layanan |
|---|---|---|---|
| 1 | Muat data liga | Hasil dan jadwal terbaru; liga yang gagal tidak menghentikan liga lain | odds |
| 2 | Cek skor | Taruhan virtual yang laganya selesai dinilai menang atau kalah, bankroll diperbarui | odds |
| 3 | Target berita | Memilih laga 24 jam ke depan yang beritanya masih bisa mengubah keputusan (hemat token) | odds |
| 4 | Ada target berita? | Bila tidak ada, langsung ke langkah 7 | - |
| 5 | News Agent | Mengubah berita menjadi sinyal JSON tervalidasi; bila gagal, alur tetap lanjut tanpa berita | news |
| 6 | Simpan sinyal berita | Sinyal dicatat di ledger | odds |
| 7 | Kandidat | Menghitung peluang model dan edge tiap laga yang punya odds | odds |
| 8 | Validasi sentimen | Menilai berita laga yang sudah lolos semua saringan; bila gagal, alur tetap lanjut | odds |
| 9 | Keputusan | Aturan edge, sentimen, Kelly, dan batas risiko; hasilnya dicatat sebagai taruhan virtual | decision |
| 10 | Buat Excel | Menulis `data/picks/daftar-taruhan-virtual-<tanggal-jam>.xlsx` | odds |

Tanpa `ODDS_API_KEY`, langkah 7 tidak punya odds kecuali Anda mengisinya di web Docker (`http://localhost:8000`), jadi Excel-nya kosong.

Memanggil webhook (URL ini aktif setelah workflow di-publish):

```powershell
curl.exe -X POST http://localhost:5678/webhook/edge-sim-run -o daftar.xlsx
```

Di Linux gunakan `curl` sebagai pengganti `curl.exe`.

## Pindah ke PC lain

GitHub hanya menyimpan kodenya. Kunci API (`.env`), riwayat laga, dan catatan taruhan (SQLite maupun Postgres di Docker) dipindahkan dengan `pindah_pc`.

1. Di PC lama, dobel-klik `pindah_pc.bat`. Hasilnya `pindahan-edge-sim-<tanggal-jam>.zip` di folder proyek. **Isinya termasuk kunci API**: pindahkan lewat USB, jangan diunggah. Buat tepat sebelum pindah, karena taruhan dan skor setelahnya tidak ikut.
2. Di PC baru, pasang [Git](https://git-scm.com/downloads), [Python 3.11 atau lebih baru](https://www.python.org/downloads/), dan [Docker Desktop](https://docs.docker.com/get-started/get-docker/) (di Windows, nyalakan juga kedua fitur di bagian [Docker](#docker-opsional)). Lalu:

   ```bash
   git clone https://github.com/adrikacang/sports-odds-edge-simulator.git
   ```

3. Seret zip itu ke `pindah_pc.bat` di folder hasil clone (Linux: `sh pindah_pc.sh berkas.zip`). Bila PC itu sudah punya catatan taruhan, Anda ditanya dulu sebelum diganti.
4. Jalankan `jalankan_n8n.bat` dan buat akun pemilik n8n yang baru. Riwayat eksekusi n8n tidak ikut pindah.
5. Di PC lama, jalankan `docker compose stop`. Bila keduanya jalan, kuota API terpakai dua kali dan catatannya bercabang.

Tanpa Docker langkahnya sama; lewati Docker Desktop dan langkah 4-5.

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

Di Linux: `.venv/bin/python -m pytest`. Per 2 Januari 2027, 374 test lulus di Windows. Bila `pytest` belum ada (penyiapan lewat `siapkan` tidak memasangnya), jalankan `pip install -e ".[dev]"` di `.venv`.

## Troubleshooting

| Gejala | Solusi |
|---|---|
| Penyiapan pertama gagal, lalu skrip terus galat | Hapus folder `.venv`, perbaiki penyebabnya (internet, versi Python), jalankan lagi |
| Docker menolak start: `isi POSTGRES_PASSWORD di .env` | Jalankan `jalankan_n8n.bat`, atau isi variabel itu di `.env` |
| Kontainer berhenti di `Starting` (Windows) | Fitur virtualisasi belum terpasang. Nyalakan keduanya (bagian Docker), lalu **Update and restart** |
| `No module named edge_sim` | Pasang paket (`pip install -e .`) atau set `PYTHONPATH=src` |
| `config.yaml` tidak ditemukan | Jalankan dari folder proyek atau set `EDGE_SIM_HOME` |
| Excel kosong | Muat data liga, isi `Isi Odds`, lihat lembar `Dilewati`; bisa juga belum ada laga dalam 2 hari (`--days 7`) |
| "Odds tidak wajar" | Periksa angka desimal (mis. 1.85) dan urutan tuan rumah/seri/tamu |
| "Laga sudah dimulai" | Odds keputusan hanya bisa diisi sebelum kickoff |
| NBA tanpa data | Isi `BALLDONTLIE_API_KEY` atau impor CSV |
| Galat 429 / pemuatan lama | Batas laju sumber data; tunggu, jangan diulang terus |
| Port sudah dipakai | `python -m edge_sim web --port 8080` |
| Host ditolak | Set `EDGE_SIM_ALLOWED_HOSTS` (default `127.0.0.1,localhost,testserver`) |
| n8n menunggu dengan pesan "Waiting for you to call the Test URL" | Yang dibuka workflow webhook. Untuk menjalankan dengan klik, buka workflow harian dan pilih `Jalankan sekarang` |
| News Agent gagal menghubungi LLM | Buka `isi_kunci.bat` untuk memakai Perplexity API, atau pastikan Ollama berjalan dan modelnya sudah diunduh, atau `LLM_PROVIDER=none` |
| "kredit API habis atau belum diisi" | Isi kredit di [halaman penagihan API Perplexity](https://console.perplexity.ai/project/billing), lalu jalankan ulang |
| Excel tidak bisa disimpan | Tutup file yang sedang terbuka atau pakai `--out` lain |

Log ada di folder `logs/`.

## Yang belum diuji

Jangan anggap hal berikut sudah terbukti bekerja:

- Adapter Apify. balldontlie sudah diuji pada 2 Januari 2027: 1.828 laga NBA selesai sejak musim 2025/26 termuat, dan menang-kalah musim ini cocok dengan [klasemen ESPN](https://www.espn.com.au/nba/table/_/sort/pointsfor/league) untuk 30 tim (Boston dan San Antonio berbeda satu laga, yaitu final NBA Cup yang tidak masuk klasemen). Pengambilan odds dari The Odds API sudah diuji pada 1 Januari 2027: 52 dari 52 laga EPL, Championship, dan La Liga serta 18 dari 18 laga Liga Champions cocok dengan jadwal, dan closing odds serta skor enam laga Championship terambil. Biaya odds 1 kredit per liga.
- Manfaat validasi sentimen terhadap odds pasar; yang diuji baru terhadap peluang model.
- LLM lewat Ollama dan API kompatibel OpenAI. Perplexity sudah diuji pada 2 Januari 2027 dengan 4 laga La Liga: 8 dari 8 tim mendapat sinyal, biaya LLM sekitar $0,0002 per tim.
- Jadwal harian n8n pukul 09.00 WIB. Workflow manualnya sudah diuji di PC ini pada 2 Januari 2027: semua kontainer menyala, dan webhook mengembalikan Excel daftar taruhan virtual dalam 6-8 detik, sudah termasuk berita dari Perplexity. Baris berstatus `usulan` belum dicatat; jadwal harian mencatat laga yang mulai dalam 24 jam berikutnya. Seluruh langkah alur harian juga sudah dijalankan di n8n lewat `Jalankan sekarang` (14 detik, semua sukses), dan jadwal 30 menitannya sudah berjalan sendiri. Mekanisme menyusul diuji di n8n terpisah: dinyalakan 75 detik setelah jadwalnya lewat, alurnya jalan sendiri tepat satu kali. Yang belum disaksikan hanya pemicu pukul 09.00 itu sendiri.
- Skor langsung NBA, perpanjangan waktu, dan laga yang dihentikan. EPL dan La Liga sudah diuji pada laga yang sedang berjalan, 2 Januari 2027.
- Instalasi dan pemakaian di Linux (termasuk skrip `.sh`) secara manual.
- Penjadwalan Task Scheduler/cron (perintah `daily` itu sendiri sudah diuji) dan klien MCP pihak ketiga.
- Keuntungan model pada uang sungguhan. Tidak ada bukti edge.
