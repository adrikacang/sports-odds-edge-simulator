# News Agent

Menghasilkan sinyal ketersediaan pemain (`NewsSignal`) per tim untuk riset simulasi. Tidak pernah memasang taruhan, dan model tidak menghitung odds, probabilitas, atau taruhan.

## Alur per tim

1. **Data terstruktur (0 token).** Liga dengan `fpl: true` memakai API Fantasy Premier League. Dampak dihitung kode: bobot absen x kebaruan (14 hari) x porsi poin pemain, lalu `-min(2, skor/0.08)`. Bila data ada, LLM tidak dipanggil (`llm_when_structured: false`).
2. **RSS tersaring.** Hanya item maksimal 7 hari, menyebut tim, dan memuat kata kunci ketersediaan (Inggris/Indonesia). HTML dibuang, judul kembar dihapus.
3. **LLM.** Prompt pendek, keluaran JSON divalidasi, diulang maksimal 2 kali. Nama pemain yang tidak ada di teks dibuang. Sumber diisi kode. Teks berita diperlakukan sebagai data tak tepercaya.

## Cara menghemat token

- Tidak ada berita relevan berarti tidak ada panggilan LLM.
- Teks dibatasi `max_articles_per_team` dan `max_chars_per_team`; jawaban dibatasi `max_output_tokens`.
- Unduhan di-cache `cache_hours` dan dipakai bersama semua pertandingan (hemat kuota data).
- Verdict di-cache per (pertandingan, tim, model, teks): berita yang sama tidak dibayar dua kali, termasuk saat `force`.
- `daily_token_budget` (perkiraan: karakter/4 + token keluaran) menghentikan panggilan bila habis.
- `fetch_articles: false` secara default; bila `true`, robots.txt dipatuhi dan hanya paragraf berkata kunci yang diambil.

## Menjalankan

```powershell
.\.venv\Scripts\python.exe -m uvicorn edge_sim.news.api:app      # GET /health, POST /signals
.\.venv\Scripts\python.exe -m edge_sim.news.mcp_server           # MCP stdio: get_news_signal
```

Untuk `python -m`, paket harus terpasang (`pip install -e .`) atau set `$env:PYTHONPATH = "src"`.

Penyedia LLM diatur di `news.provider`: `ollama` (`OLLAMA_URL`), `openai` (`OPENAI_BASE_URL`, `OPENAI_API_KEY`), atau `none`.
