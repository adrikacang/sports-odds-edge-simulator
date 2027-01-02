# Kontrak API halaman web

Semua endpoint berada di origin yang sama dengan halaman (`http://127.0.0.1:8000`), JSON UTF-8.

- Waktu: ISO 8601 UTC berakhiran `Z`. Halaman menampilkannya dalam `status.timezone` (WIB).
- Uang: number dalam `status.currency` (IDR).
- Probabilitas, edge, ROI, CLV, drawdown: pecahan (`0.04` berarti 4%).
- Nilai yang tidak bisa dihitung: `null`.
- Error: HTTP 4xx/5xx dengan body `{"detail": "pesan berbahasa Indonesia"}`.
- `draw` bernilai `null` atau tidak ada untuk basket.

## GET /api/status

```json
{
  "mode": "simulation",
  "currency": "IDR",
  "timezone": "Asia/Jakarta",
  "initial_bankroll": 1000000,
  "leagues": [
    {"key": "EPL", "name": "English Premier League", "sport": "soccer", "market": "1X2",
     "odds_source": "manual",
     "history": {"matches": 550, "updated_at": "2027-01-01T09:00:00Z", "note": null}}
  ],
  "keys": {"ODDS_API_KEY": false, "BALLDONTLIE_API_KEY": false},
  "news": {"enabled": true, "provider": "ollama", "model": "qwen2.5:7b", "available": false, "detail": "Ollama tidak terjangkau"},
  "sentiment": {"enabled": true, "model": "pplx-decider-v1.3", "max_gap": 1.0, "available": true},
  "models": {"soccer": ["poisson", "elo", "logistic"], "basketball": ["elo", "logistic"],
             "default": {"soccer": "poisson", "basketball": "elo"}},
  "risk": {"min_edge": 0.04, "max_edge": 0.20, "min_confidence": 0.6, "kelly_fraction": 0.25, "max_stake_pct": 0.10,
           "max_daily_exposure_pct": 0.20, "daily_stop_loss_pct": 0.05},
  "automation": {"daily_run": "09:00", "next_run": "2027-01-03T02:00:00Z", "online": true},
  "datasets": [
    {"key": "sample", "label": "Data sintetis (contoh)", "synthetic": true,
     "from": "2024-08-01T00:00:00Z", "to": "2026-05-30T00:00:00Z",
     "leagues": [{"key": "EPL-SIM", "sport": "soccer", "matches": 760}]}
  ]
}
```

`odds_source` bernilai `"theoddsapi"` atau `"manual"`. `sentiment.available` false: `PERPLEXITY_API_KEY` belum diisi,
jadi taruhan model dicatat tanpa validasi sentimen.

`automation`: jadwal harian n8n berikutnya, untuk hitung mundur. Jamnya dari `app.daily_run` di `config.yaml`, bukan dibaca
dari n8n. `online` false: n8n tidak menjawab, jadi jadwalnya tidak akan jalan.

## POST /api/backtest

Body (semua opsional kecuali `dataset`):

```json
{"dataset": "sample", "leagues": ["EPL-SIM"], "soccer_model": "poisson", "basketball_model": "elo",
 "initial_bankroll": 100000, "use_news": true, "start_date": "2025-08-01", "end_date": null}
```

Respons:

```json
{
  "run_id": "bt-20270101-163000",
  "dataset": "sample",
  "synthetic": true,
  "params": {},
  "summary": {
    "n_matches": 1000, "n_bets": 150, "wins": 60, "hit_rate": 0.40,
    "total_staked": 200000, "profit": 6000, "roi": 0.03, "roi_ci_low": -0.02, "roi_ci_high": 0.08,
    "initial_bankroll": 100000, "final_bankroll": 106000, "growth": 0.06,
    "max_drawdown": 0.12, "avg_odds": 2.4, "avg_edge": 0.07,
    "clv_mean": 0.02, "clv_fair_mean": 0.01, "clv_beat_rate": 0.55,
    "brier_model": 0.58, "brier_model_no_news": 0.59, "brier_market": 0.57, "brier_closing": 0.56,
    "log_loss_model": 0.98, "log_loss_closing": 0.96,
    "skipped": {"edge": 800, "confidence": 20, "stop_loss": 2, "exposure": 5, "odds": 0, "stake": 0},
    "verdict": {"level": "warning", "title": "Belum ada bukti edge", "detail": "..."}
  },
  "equity": [{"t": "2025-08-01T12:00:00Z", "bankroll": 100000}],
  "calibration": {
    "model": [{"p_mean": 0.07, "observed": 0.06, "n": 120}],
    "closing": [{"p_mean": 0.08, "observed": 0.07, "n": 130}]
  },
  "by_league": [{"league": "EPL-SIM", "n_bets": 100, "profit": 400000, "roi": 0.03, "clv_mean": 0.01}],
  "bets": [
    {"kickoff": "2025-08-16T14:00:00Z", "league": "EPL-SIM", "home": "A", "away": "B", "selection": "home",
     "odds": 2.10, "closing_odds": 2.00, "clv": 0.05, "p_model": 0.52, "p_market": 0.47, "edge": 0.092,
     "stake": 150000, "score": "2-1", "result": "won", "pnl": 165000, "bankroll_after": 10165000}
  ]
}
```

`verdict.level`: `good`, `warning`, atau `bad`. Jika `synthetic` true, halaman wajib menampilkan peringatan
bahwa hasil data sintetis bukan bukti edge di pasar nyata.

## GET /api/matches?league=EPL&days=7

Laga mendatang untuk paper trading.

```json
{
  "league": "EPL",
  "generated_at": "2027-01-01T09:30:00Z",
  "note": null,
  "matches": [
    {
      "match_id": "EPL:20270102:arsenal-vs-ipswich-town",
      "league": "EPL", "sport": "soccer", "kickoff": "2027-01-02T15:00:00Z",
      "home": "Arsenal", "away": "Ipswich Town",
      "probabilities": {"model": {"home": 0.56, "draw": 0.23, "away": 0.21},
                        "market": {"home": 0.52, "draw": 0.26, "away": 0.22}},
      "confidence": 0.9,
      "news_shift": 0.01,
      "news": [{"team": "Arsenal", "impact": -1.0, "confidence": 0.8, "absent_players": ["Saka"],
                "sources": ["https://..."], "origin": "structured", "as_of": "2027-01-01T08:00:00Z"}],
      "sentiment": {"home": 0.5, "away": -0.8, "sources": ["https://..."], "as_of": "2027-01-01T09:20:00Z"},
      "odds": {"home": 1.90, "draw": 3.50, "away": 4.20, "source": "manual", "captured_at": "2027-01-01T09:00:00Z"},
      "evaluation": {"selection": "home", "odds": 1.90, "p_model": 0.56, "edge": 0.064, "stake": 1700,
                     "action": "bet", "alasan": "..."},
      "bet": null
    }
  ]
}
```

- `probabilities.model` null: riwayat hasil belum dimuat atau tim tidak dikenal.
- `evaluation.edges`: edge tiap hasil menurut model; kosong bila laga belum bisa dinilai. Edge di atas `risk.max_edge`
  (20%) membuat model melewati laga itu; pengguna tetap bisa memilihnya lewat `manual`.
- `sentiment`: nilai berita -2 sampai +2 dibanding kondisi biasa tim itu sendiri; null bila belum dicek, dan `sources`
  kosong bila tidak ada berita (dianggap netral). Model menolak taruhannya bila nilai tim pilihannya `max_gap` atau
  lebih di bawah lawannya.
- `odds` null: belum ada odds (isi manual). Tanpa odds, `evaluation` null.
- `bet` terisi `{"id": 1, "selection": "home", "odds": 1.9, "stake": 1700, "status": "pending"}` bila laga sudah dipasang.

## GET /api/champion?league=UCL

Peluang juara turnamen dari 20.000 simulasi. Hasilnya disimpan di memori selama data dan tanggalnya tidak berubah.

```json
{
  "league": "UCL", "name": "UEFA Champions League", "season": "2026/27",
  "generated_at": "2027-01-01T14:45:00Z", "simulations": 20000,
  "stage": "league", "stage_label": "Fase liga: 108 dari 144 laga selesai",
  "next_kickoff": "2027-01-19T17:45:00Z", "champion": null, "note": null,
  "teams": [
    {"team": "Barcelona", "rank": 2, "played": 6, "points": 15, "goal_diff": 9, "history_matches": 130,
     "p_top8": 0.97, "p_r16": 0.99, "p_qf": 0.7, "p_sf": 0.5, "p_final": 0.3, "p_title": 0.2, "fair_odds": 5.0}
  ]
}
```

- `stage`: `league`, `playoff`, `r16`, `qf`, `sf`, `final`, `done`.
- `teams` urut dari `p_title` tertinggi. `fair_odds` = 1 / `p_title`, atau `null` bila klub tidak pernah juara di simulasi.
- Data belum dimuat atau jadwalnya belum lengkap: HTTP 200 dengan `teams: []` dan penjelasan di `note`.
- Liga tanpa babak gugur: HTTP 400.

## POST /api/odds

Input odds manual. `kind`: `decision` (default) atau `closing`.

```json
{"match_id": "...", "home": 1.90, "draw": 3.50, "away": 4.20, "kind": "decision"}
```

Respons: `{"ok": true, "match": <objek laga seperti di atas>}`.

## POST /api/bets

Catat taruhan VIRTUAL. Minimal salah satu daftar harus terisi:

- `match_ids`: ikuti keputusan model. Hasil dan stake ditentukan mesin; laga yang tidak lolos aturan dilewati. Sentimen
  beritanya dicek dulu (sekitar 1 detik per laga).
- `manual`: hasil dan stake pilihan pengguna. Aturan edge, confidence, dan Kelly tidak berlaku, tetapi batas modal
  (minimum, maksimum per taruhan, batas harian, stop-loss) tetap berlaku.

```json
{"match_ids": ["..."], "manual": [{"match_id": "...", "selection": "home", "stake": 5000}]}
```

Respons:

```json
{"decisions": [{"match_id": "...", "home_team": "A", "away_team": "B", "market": "1X2", "selection": "home",
                "odds": 1.9, "p_model": 0.56, "edge": 0.064, "stake": 1700, "action": "bet", "alasan": "..."}],
 "errors": [], "account": {}}
```

`errors`: penyebab sentimen tidak bisa dicek. Taruhannya tetap dicatat.

## GET /api/account

```json
{
  "initial_bankroll": 100000, "bankroll": 100000, "open_exposure": 1700, "available": 98300,
  "today": {"date": "2027-01-01", "start_bankroll": 100000, "exposure": 1700, "realized_pnl": 0,
            "stop_loss_active": false},
  "summary": {"n_bets": 1, "settled": 0, "wins": 0, "losses": 0, "pending": 1, "staked": 0, "profit": 0, "roi": null,
              "hit_rate": null, "expected_wins": null, "clv_mean": null, "clv_count": 0, "clv_beat_rate": null,
              "by_source": {"model": {"n_bets": 1, "...": "..."}, "manual": {"n_bets": 0, "...": "..."}},
              "vetoed": {"n_bets": 0, "wins": 0, "losses": 0, "pending": 0, "roi": null}},
  "equity": [{"t": "2027-01-01T09:00:00Z", "bankroll": 100000}],
  "bets": [
    {"id": 1, "match_id": "...", "decided_at": "2027-01-01T09:00:00Z", "kickoff": "2027-01-02T15:00:00Z",
     "league": "EPL", "sport": "soccer", "home": "A", "away": "B", "selection": "home", "odds": 1.9,
     "closing_odds": null, "clv": null, "p_model": 0.56, "edge": 0.064, "stake": 1700,
     "status": "pending", "source": "model", "score": null, "pnl": null, "alasan": "..."}
  ]
}
```

`status`: `pending`, `won`, `lost`, `void`. `source`: `model` atau `manual`; `summary.by_source` memisahkan hasil
keduanya agar pilihan manual tidak ikut menilai model. `summary.vetoed`: taruhan model yang ditolak sentimen dan hasilnya
andai tetap dipasang dengan jumlah sama rata.

- `staked`, `profit`, `roi`, `hit_rate`: hanya taruhan yang sudah selesai (`settled`).
- `expected_wins`: jumlah kemenangan bila peluang model benar; null bila ada taruhan selesai tanpa peluang model.
- `clv_mean`, `clv_count`, `clv_beat_rate`: semua taruhan yang punya closing odds, termasuk yang masih menunggu. Sebelum
  kickoff, closing odds masih sementara.
- `equity`: bankroll sesudah tiap taruhan selesai, menurut waktu kickoff; kosong bila belum ada yang selesai.

## GET /api/analytics

Kinerja dan seluruh riwayat taruhan tiap akun, yang aktif lebih dulu. Akun arsip tanpa taruhan tidak disertakan.

```json
{
  "generated_at": "2027-01-02T15:00:00Z",
  "accounts": [
    {"id": 2, "active": true, "created_at": "2027-01-01T18:05:00Z", "initial_bankroll": 1000000, "bankroll": 1025874,
     "summary": {"n_bets": 9, "...": "...", "roi_ci_low": -1.0, "roi_ci_high": 0.58, "clv_fair_mean": -0.04,
                 "max_drawdown": 0.02},
     "verdict": {"level": "warning", "title": "Sampel terlalu kecil untuk disimpulkan", "detail": "..."},
     "equity": [{"t": "2027-01-01T18:54:00Z", "bankroll": 1000000}],
     "daily": [{"date": "2027-01-02", "settled": 3, "wins": 2, "losses": 1, "profit": 25874, "...": "...",
                "bankroll": 1025874}],
     "groups": {"source": [{"key": "model", "...": "..."}], "league": [], "selection": [], "odds": []},
     "vetoed": {"n_bets": 0, "wins": 0, "losses": 0, "pending": 0, "roi": null},
     "bets": []}
  ]
}
```

- `summary`, `daily`, dan isi `groups` memakai kolom yang sama dengan `account.summary`; `bets` sama dengan `account.bets`,
  tetapi urut dari kickoff terbaru.
- `verdict` null bila belum ada taruhan yang selesai. `roi_ci_*`: rentang 95% (bootstrap), null bila kurang dari dua.
- `daily.date`: tanggal laga menurut `status.timezone`, terbaru dulu.

## GET /api/live

Skor berjalan untuk taruhan yang laganya sudah mulai, di akun aktif. Hanya tampilan: ledger tidak berubah dan kredit The Odds
API tidak terpakai. Server menyimpan jawabannya `refresh_seconds` detik per liga, jadi memanggil lebih sering tidak ada gunanya.

```json
{
  "generated_at": "2027-01-02T16:20:00Z", "refresh_seconds": 60, "errors": [],
  "bets": [
    {"bet_id": 15, "match_id": "EPL:20270102:sunderland-vs-hull-city", "phase": "second_half",
     "home_score": 1, "away_score": 0, "minute": 62, "minute_official": true, "ends_at": "2027-01-02T16:55:00Z",
     "remaining_minutes": null, "period": null, "clock": null, "source": "FPL",
     "winning": false, "pnl_if_now": -23600, "as_of": "2027-01-02T16:20:00Z"}
  ]
}
```

- `phase`: `scheduled` (jamnya lewat, sumbernya belum mencatat kickoff), `first_half`, `half_time`, `second_half`,
  `extra_time`, `playing` (basket), `finished`, `stopped` (ditunda atau dihentikan), `ended` (tanpa skor langsung dan
  seharusnya sudah selesai).
- Sepak bola: `ends_at` = perkiraan peluit akhir, null saat tinggal waktu tambahan. `minute_official` false: menitnya
  diperkirakan dari jam kickoff.
- Basket: `period`, `clock`, dan `remaining_minutes` (sisa waktu main, bukan waktu nyata).
- `source` null: laga itu tidak punya skor langsung. Laga yang mulai lebih dari 4 jam lalu tidak dicari lagi.
- `winning` dan `pnl_if_now`: hasil taruhan bila laga berakhir dengan skor itu; null bila skornya tidak bisa dipakai menilai
  (belum ada, atau sudah termasuk perpanjangan waktu sepak bola).

## POST /api/check-scores

Ambil hasil pertandingan lalu selesaikan taruhan virtual. Body `{}`.

```json
{"checked": 3,
 "settled": [{"bet_id": 1, "match": "A vs B", "score": "2-1", "status": "won", "pnl": 1530}],
 "still_pending": 2,
 "errors": [],
 "account": {}}
```

## POST /api/results

Skor manual: `{"match_id": "...", "home_score": 2, "away_score": 1}`. Respons sama dengan check-scores.
Sepak bola memakai skor menit ke-90 (tanpa perpanjangan waktu dan penalti), basket skor akhir termasuk overtime.

## POST /api/closing-snapshot

Simpan closing odds untuk taruhan yang belum mulai (butuh ODDS_API_KEY). Body `{}`.
Respons: `{"captured": 1, "errors": []}`.

## POST /api/account/reset

`{"initial_bankroll": 100000}` membuat akun simulasi baru (akun lama diarsipkan). Respons: objek account.

## POST /api/data/refresh

`{"league": "ISL"}` memuat riwayat hasil dan jadwal di latar belakang. Respons 202: `{"state": "running"}`.

## GET /api/data/status

```json
{"leagues": {"EPL": {"state": "idle", "matches": 550, "updated_at": "2027-01-01T09:00:00Z", "message": null}}}
```

`state`: `idle`, `running`, `error`.

## POST /api/risk-sim

Simulator risiko Monte Carlo (edukasi). Stake dihitung dari `p_model` (keyakinan model), hasil laga diundi
dari `p_true` (peluang sebenarnya), memakai aturan risiko yang sama dengan mesin keputusan.

Body (semua opsional; nilai di bawah adalah default, `initial_bankroll` mengikuti `config.yaml`):

```json
{"odds": 2.1, "p_model": 0.52, "p_true": 0.47, "n_bets": 500, "bets_per_day": 3,
 "initial_bankroll": 100000, "paths": 2000, "seed": 1}
```

Batas: `odds` 1.01–100; `p_model`,`p_true` 0.001–0.999; `n_bets` 10–5000; `bets_per_day` 1–20;
`paths` 100–5000; `paths x n_bets` maksimal 5.000.000.

Respons:

```json
{
  "edge_model": 0.092, "edge_true": -0.013, "eligible": true,
  "stake_fraction": 0.02, "min_edge": 0.04, "max_edge": 0.20,
  "points": [{"bet": 0, "p5": 100000, "p25": 100000, "p50": 100000, "p75": 100000, "p95": 100000}],
  "final": {"p5": 70000, "p50": 93000, "p95": 125000, "mean": 95000},
  "prob_loss": 0.68,
  "max_drawdown": {"p50": 0.22, "p95": 0.41},
  "prob_drawdown_over_20": 0.57,
  "stop_loss_days_mean": 0.4,
  "bets_placed_mean": 498.2
}
```

- `stake_fraction`: porsi bankroll per taruhan sesudah 0.25 Kelly dan batas maksimum.
- `eligible` false: edge model di luar rentang `min_edge` sampai `max_edge`, sehingga tidak ada taruhan sama sekali (garis datar).
- `points`: paling banyak sekitar 101 titik untuk grafik.

## GET /api/picks.xlsx?days=2

Unduhan Excel (attachment) daftar taruhan virtual: lembar "Pilihan" (tim dan jumlah), "Juara UCL",
"Isi Odds", dan "Dilewati". Berisi taruhan tercatat yang belum dinilai (juga yang laganya sudah mulai) dan usulan yang belum dicatat; tidak mencatat apa pun.
Di halaman cukup tautan biasa: `<a href="/api/picks.xlsx?days=2" download>`.

## POST /api/news/refresh

`{"match_ids": ["..."]}` menjalankan News Agent, lalu mengecek sentimen laga yang lolos semua saringan lain.
Respons: `{"signals": 2, "llm_calls": 1, "tokens_estimated": 900, "searches": 2, "skipped_low_edge": 1,
"sentiment_checks": 1, "errors": [], "notes": []}`.
