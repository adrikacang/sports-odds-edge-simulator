# Validasi model pada data NYATA (riset/simulasi, modal virtual)

Dibuat 1 Januari 2027. Bagian "Pengaruh batas taruhan yang lebih longgar", "Edge yang terlalu besar", dan "Sentimen berita" ditambahkan 2 Januari 2027; bagian lain memakai aturan modal lama (Rp10 juta, maksimum 2% per taruhan dan 6% per hari) dan tanpa batas edge.

## Jawaban singkat

Tidak ada bukti bahwa Elo, Poisson, atau logistik punya edge terhadap odds pasar.

- Pada EPL (3.516 laga), Championship (5.198), dan La Liga (3.558) 2005-2015 serta NBA 2011-2022 (13.819), Brier semua model lebih buruk daripada closing line, dan interval 95% selisihnya seluruhnya di atas nol.
- Backtest bawaan pada keempat dataset panjang merugi dan menghabiskan sekitar 95% bankroll virtual.
- Melonggarkan batas taruhan (2% per taruhan dan 6% per hari menjadi 10% dan 20%) memperbesar kerugian: dari modal Rp1.000.000, rata-rata sisa di akhir musim turun dari Rp740.166 menjadi Rp565.167, dan musim terburuk lebih dalam di keempat liga. Musim untung 6 dari 41, sebelumnya 4.
- Edge yang sangat besar hampir selalu kesalahan model: pilihan sepak bola dengan edge di atas 50% rugi 51,3%. Sejak 2 Januari 2027 laga dengan edge di atas 20% dilewati; kerugiannya mengecil (rata-rata sisa modal Rp788.390), tetapi tetap rugi.
- Menurut Brier periode uji, campuran model+pasar terbaik selalu bobot model 0, yaitu pasar saja.
- Liga Champions 2007-2015 (1.000 laga) dengan model antarliga: log loss 0,930 berbanding 0,911 milik pasar, ROI stake datar -13,6%. Prediksi juaranya baru bisa diuji pada dua musim, dan favorit per 1 Januari gagal juara di keduanya.
- Sentimen berita (368 laga, Desember 2026) belum terbukti membantu: tim yang beritanya jauh lebih buruk menang 33,9%, sedangkan model memperkirakan 38,2%. Arahnya sesuai, tetapi beda sebesar itu masih bisa kebetulan.
- Satu-satunya dataset dengan ROI positif pada backtest bawaan (EPL 2015-16, 211 laga) hasilnya tidak signifikan, CLV-nya praktis nol, dan masih cocok dengan keberuntungan.

## Data, lisensi, dan URL

| Dataset proyek | Isi | Sumber | Lisensi |
|---|---|---|---|
| `epl_2005_2015_closing` | 3.602 laga, 3.576 ber-odds (rata-rata closing antar bandar), Jan 2005 - Mei 2015 | [Beat The Bookie di Kaggle](https://www.kaggle.com/datasets/austro/beat-the-bookie-worldwide-football-dataset) | CC BY-SA 4.0 |
| `epl_2015_16_prematch` | 228 laga (211 ber-odds), Sep 2015 - Feb 2016: median odds 1 jam sebelum kickoff dan saat kickoff; 3.602 laga lama dipakai melatih | sama | CC BY-SA 4.0 |
| `championship_2005_2015_closing` | 5.260 laga, 5.258 ber-odds (rata-rata closing), Jan 2005 - Mei 2015 | sama | CC BY-SA 4.0 |
| `laliga_2005_2015_closing` | 3.630 laga, 3.618 ber-odds (rata-rata closing), Jan 2005 - Mei 2015 | sama | CC BY-SA 4.0 |
| `nba_2011_2022_closing` | 13.892 laga, 13.884 ber-odds (closing moneyline), 2011-12 s.d. 2021-22 | [repositori flancast90 di GitHub](https://github.com/flancast90/sportsbookreview-scraper), berkas [nba_archive_10Y.json](https://raw.githubusercontent.com/flancast90/sportsbookreview-scraper/main/data/nba_archive_10Y.json) | MIT (repositori) |

Dokumen pendukung dataset sepak bola: [makalah Kaunitz, Zhong, Kreiner](https://arxiv.org/pdf/1710.02824) dan [kode BeatTheBookie](https://github.com/Lisandro79/BeatTheBookie) (GPL-3.0, tidak disalin ke proyek). Makalah itu menyebut odds dikumpulkan penulis dari portal odds daring; portalnya tidak dirinci dan football-data.co.uk tidak disebut.

Catatan lisensi:
- CC BY-SA 4.0 mewajibkan atribusi dan lisensi yang sama bila turunan datanya dibagikan. Folder `data/` saat ini tidak masuk git.
- Data NBA berasal dari sportsbookreview.com, sebuah situs odds. Lisensi MIT mencakup repositorinya, tetapi hak atas data asalnya tidak jelas. Situs asal tidak diakses; hanya salinan di GitHub. Pakai untuk riset pribadi saja, jangan disebarkan ulang.
- football-data.co.uk tidak diakses, dan datasetnya tidak dipakai dalam validasi ini.

### Sumber riwayat EPL aplikasi (sudah diganti)

Aplikasi sempat memakai [datasets/football-datasets](https://github.com/datasets/football-datasets), yang menurut README-nya berasal dari football-data.co.uk (situs yang diblokir). Pada 1 Januari 2027 sumber itu dihapus dari kode dan config. Riwayat EPL sekarang dari [openfootball](https://github.com/openfootball/football.json) (CC0, musim lalu) dan [API Fantasy Premier League](https://fantasy.premierleague.com/api/fixtures/) (musim berjalan). Berkas lama tidak dihapus, hanya dipindahkan ke `data/history/lama-football-datasets/`.

### Sumber yang dicek tetapi tidak dipakai

| Sumber | Alasan |
|---|---|
| [PunditRival di Zenodo](https://zenodo.org/records/24891216), CC BY 4.0, Pinnacle open+close 2022-2026 | Harga berasal dari football-data.co.uk menurut [artikel pembuatnya](https://punditrival.com/research/can-a-goal-model-beat-the-closing-line). Hanya boleh dipakai bila pengguna setuju |
| [Zenodo 22055597](https://zenodo.org/records/22055597), EPL 2000-2026 | Asal data belum bisa dipastikan, kemungkinan turunan; tidak diunduh |
| [odds-api.io](https://odds-api.io/historical-odds-api), CC BY 4.0 | Contoh vendor, closing 2025-26 saja; tidak diunduh (opsi lanjutan) |
| [minmaxxxer/nba-nfl-historical-odds](https://github.com/minmaxxxer/nba-nfl-historical-odds), CC BY 4.0 | Hanya peluang konsensus tanpa margin, bukan harga yang bisa dipertaruhkan |
| [Dataset line movement di Hugging Face](https://huggingface.co/datasets/Karmane/us-pro-sports-betting-line-movement-2025-2027), CC BY 4.0 | Akses ditolak (401) |
| [nba-odds-data di Kaggle](https://www.kaggle.com/datasets/christophertreasure/nba-odds-data) | Lisensi "Other", tidak jelas |
| [football-games-odds di Kaggle](https://www.kaggle.com/datasets/eladsil/football-games-odds) | Lisensi tidak diketahui |
| `odds_series_b` dari Beat The Bookie (Mar-Nov 2016, 43,8 MB) | Melewati batas unduhan 50 MB |

Total unduhan sekitar 43,5 MB.

## Metode

- Walk-forward memakai engine backtest proyek: model hanya dilatih dengan laga yang sudah selesai pada waktu keputusan. Parameter model memakai nilai bawaan. Modul berita tidak teruji (`news.csv` kosong).
- Dua cara menghitung taruhan:
  1. Bawaan (`edge_sim backtest`): bankroll Rp10 juta dan semua batas risiko. Bila bankroll turun ke sekitar Rp500 ribu, stake maksimum 2% jatuh di bawah stake minimum Rp10.000 sehingga taruhan berhenti. Karena itu angka periode panjang terpotong.
  2. Analisis tambahan (`scripts/analyze_historical_odds.py`): stake datar 1 unit, aturan pilih sama (edge terbesar >= `min_edge`, confidence >= 0,6), tanpa bankroll dan batas harian. Perilaku default dan batas risiko proyek tidak diubah.
- Peluang pasar tanpa margin memakai metode Shin (bawaan proyek).
- Interval 95% analisis tambahan memakai bootstrap per hari pertandingan.
- Tuning dan uji dipisah:

| Liga | Tuning | Uji |
|---|---|---|
| EPL, Championship, La Liga closing | 2005-06 s.d. 2009-10 | 2011-12 s.d. 2014-15 |
| NBA | 2011-12 s.d. 2016-17 | 2017-18 s.d. 2021-22 |
| EPL pra-laga | memakai parameter tuning EPL 2005-2010 | Sep 2015 - Feb 2016 |

- Parameter yang dicoba: `min_edge` 0,04 / 0,06 / 0,08 / 0,10 / 0,15 dan bobot model w 1 / 0,75 / 0,5 / 0,25 / 0,1 / 0 (sisanya peluang pasar tanpa margin).
- CLV = odds yang diambil / odds closing - 1. CLV fair = odds yang diambil x peluang closing tanpa margin - 1. Pada dataset "closing saja", harga keputusan sama dengan closing, sehingga CLV tidak terukur dan CLV fair hanya mencerminkan margin.

## Hasil

### Backtest bawaan (seluruh periode)

| Dataset / model | Laga dinilai | Taruhan | ROI [95%] | CLV / CLV fair | Brier model / closing | Bankroll akhir | Max drawdown |
|---|---|---|---|---|---|---|---|
| EPL closing, Poisson | 3516 | 1160 | -14,55% [-24,4; -4,0] | tidak terukur | 0,5752 / 0,5631 | Rp494.926 | 95,3% |
| EPL closing, Elo | 3516 | 721 | -22,11% [-38,8; -4,6] | tidak terukur | 0,5808 / 0,5631 | Rp492.812 | 95,2% |
| EPL closing, logistik | 3516 | 1075 | -16,06% [-25,0; -6,9] | tidak terukur | 0,5853 / 0,5631 | Rp499.921 | 95,2% |
| NBA, Elo | 13819 | 3753 | -6,65% [-11,7; -1,3] | tidak terukur | 0,4312 / 0,4089 | Rp498.630 | 95,0% |
| NBA, logistik | 13819 | 2743 | -7,89% [-13,8; -1,4] | tidak terukur | 0,4282 / 0,4089 | Rp488.818 | 95,2% |
| EPL pra-laga, Poisson | 211 | 123 | +12,86% [-18,6; 46,2] | +0,07% / -5,55% | 0,6276 / 0,6207 | Rp12,47 juta | 17,5% |
| EPL pra-laga, Elo | 211 | 130 | +19,87% [-12,3; 55,0] | +0,12% / -5,79% | 0,6233 / 0,6207 | Rp14,47 juta | 23,3% |
| EPL pra-laga, logistik | 211 | 132 | +26,89% [-1,9; 57,5] | +0,19% / -5,02% | 0,6268 / 0,6207 | Rp16,68 juta | 16,2% |

Hasil Championship dan La Liga ada di bagian berikutnya.

### Championship dan La Liga 2005-2015

Metodenya sama dengan EPL closing. Backtest bawaan (seluruh periode):

| Liga / model | Laga dinilai | Taruhan | ROI [95%] | Brier model / closing | Bankroll akhir |
|---|---|---|---|---|---|
| Championship, Poisson | 5198 | 1519 | -9,27% [-18,0; -0,4] | 0,6399 / 0,6318 | Rp491.011 |
| Championship, Elo | 5198 | 1307 | -17,90% [-26,3; -9,0] | 0,6402 / 0,6318 | Rp491.138 |
| Championship, logistik | 5198 | 1318 | -16,22% [-26,9; -5,8] | 0,6442 / 0,6318 | Rp499.810 |
| La Liga, Poisson | 3558 | 790 | -28,27% [-41,0; -15,5] | 0,5884 / 0,5721 | Rp499.516 |
| La Liga, Elo | 3558 | 891 | -17,30% [-31,4; -2,8] | 0,5918 / 0,5721 | Rp491.888 |
| La Liga, logistik | 3558 | 811 | -28,49% [-39,9; -16,2] | 0,5965 / 0,5721 | Rp499.017 |

Stake datar, selisih Brier terhadap closing, dan keyakinan model:

| Liga / model | ROI datar, semua [95%] | ROI datar, periode uji [95%] | Selisih Brier [95%] | Peluang model / pasar / nyata |
|---|---|---|---|---|
| Championship, Poisson | -7,3% [-13,3; -1,3] | -11,8% [-20,1; -3,7] | +0,0081 [+0,0055; +0,0109] | 37,4% / 30,4% / 30,4% |
| Championship, Elo | -12,1% [-18,4; -5,6] | -11,7% [-20,5; -3,0] | +0,0084 [+0,0059; +0,0110] | 37,4% / 30,6% / 29,1% |
| Championship, logistik | -12,8% [-19,1; -6,3] | -13,1% [-21,7; -3,9] | +0,0124 [+0,0093; +0,0157] | 35,7% / 28,6% / 27,1% |
| La Liga, Poisson | -15,3% [-23,1; -6,8] | -1,6% [-14,8; +13,1] | +0,0164 [+0,0122; +0,0207] | 33,3% / 25,8% / 24,1% |
| La Liga, Elo | -15,0% [-22,6; -7,0] | -7,7% [-19,6; +4,3] | +0,0197 [+0,0151; +0,0245] | 31,0% / 22,7% / 22,0% |
| La Liga, logistik | -18,6% [-25,0; -12,1] | -12,2% [-22,2; -1,5] | +0,0244 [+0,0193; +0,0298] | 38,6% / 29,6% / 27,0% |

Pembanding tanpa model (semua pilihan): Championship -7,89% dengan margin 8,48%, La Liga -9,50% dengan margin 7,53%. Pilihan model tidak lebih baik daripada bertaruh asal, kecuali Poisson Championship yang setara.

- Kenyataan kembali mengikuti pasar, bukan model (kolom terakhir).
- Poisson La Liga hampir impas pada periode uji, dan menjadi +1,2% s.d. +1,8% bila `min_edge` dinaikkan ke 0,06-0,15. Intervalnya lebar dan mencakup nol, sementara periode tuning rugi 26,9%, jadi ini bukan bukti edge.
- Pada Poisson Championship, bobot model 0,25 sedikit lebih baik saat tuning, tetapi pada periode uji pasar saja (bobot 0) tetap terbaik.

### Pengaruh batas taruhan yang lebih longgar

Modal baru Rp1.000.000 setiap musim, minimum Rp5.000 per taruhan, model bawaan, stop-loss harian 5%. Kolom menunjukkan batas per taruhan / per hari; yang dipakai sekarang 10% / 20%. Angka dari `python scripts/compare_limits.py`.

| Liga (musim) | Rata-rata modal akhir 2% / 6% | 10% / 6% | 10% / 20% | Musim terburuk 2% / 6% | 10% / 6% | 10% / 20% | Musim untung |
|---|---|---|---|---|---|---|---|
| EPL (10) | Rp672.318 | Rp652.735 | Rp633.017 | Rp476.147 | Rp398.022 | Rp307.710 | 0 / 1 / 2 |
| Championship (10) | Rp752.255 | Rp706.464 | Rp699.511 | Rp482.515 | Rp361.562 | Rp209.208 | 1 / 2 / 2 |
| La Liga (10) | Rp665.740 | Rp637.216 | Rp534.628 | Rp458.340 | Rp382.952 | Rp265.073 | 0 / 1 / 0 |
| NBA (11) | Rp858.517 | Rp982.561 | Rp409.118 | Rp249.463 | Rp78.845 | Rp45.211 | 3 / 3 / 2 |
| Semua (41) | Rp740.166 | Rp750.545 | Rp565.167 | Rp249.463 | Rp78.845 | Rp45.211 | 4 / 7 / 6 |

- Batas yang lebih longgar memperbesar taruhan, bukan memperbaiki pilihan. Karena pilihannya rata-rata rugi, kerugiannya ikut membesar.
- Rata-rata NBA pada 10% / 6% tertarik oleh satu musim yang berakhir Rp3,9 juta.
- Hitungan seperempat Kelly mencapai batas 10% hanya pada 0-0,4% pilihan sepak bola dan 7,8% pilihan NBA. Karena itu batas harian lebih berpengaruh daripada batas per taruhan.
- Stop-loss harian 5% hanya menahan taruhan baru setelah kerugiannya tercatat. Bila semua taruhan dicatat sekaligus, satu hari buruk bisa menghabiskan sekitar 20% modal.

### Edge yang terlalu besar

Stake datar 1 unit pada pilihan model bawaan di EPL, Championship, dan La Liga 2005-2015 (6.319 pilihan), dikelompokkan menurut besar edge. Angka dari `python scripts/edge_buckets.py`.

| Edge menurut model | Pilihan | Peluang model | Peluang pasar | Kenyataan | ROI [95%] |
|---|---|---|---|---|---|
| 4-10% | 2.273 | 38,3% | 33,4% | 32,7% | -11,3% [-17,5; -5,6] |
| 10-20% | 2.024 | 35,9% | 29,0% | 29,6% | -3,8% [-11,1; +3,9] |
| 20-30% | 997 | 33,1% | 24,4% | 21,0% | -19,7% [-31,2; -8,2] |
| 30-50% | 679 | 28,1% | 18,3% | 17,8% | -12,4% [-27,7; +6,7] |
| di atas 50% | 346 | 24,9% | 12,7% | 7,5% | -51,3% [-71,1; -30,4] |

- Di semua kelompok kenyataan dekat dengan pasar atau lebih buruk, bukan dengan model.
- Edge terbesar biasanya lawan dari favorit kuat: model meremehkan favorit, lalu menganggap odds besar lawannya kemurahan. Pilihan dengan odds 8 ke atas rugi 32,2% (590 pilihan).

Karena itu `risk.max_edge: 0.20` dipasang: bila salah satu hasil punya edge di atas 20%, seluruh laga dilewati. Batasnya dipilih hanya dari laga sebelum 1 Juli 2010, lalu diuji pada laga sesudahnya:

| Batas edge | ROI 2005-2010 (memilih) | ROI 2010-2015 (menguji) [95%] |
|---|---|---|
| Tanpa batas | -16,0% | -9,1% [-15,0; -3,0] |
| 50% | -13,2% | -7,4% [-14,5; -0,4] |
| 40% | -12,4% | -7,2% [-14,0; 0,0] |
| 30% | -11,9% | -8,1% [-14,9; -2,0] |
| **20%** | **-10,0%** | **-5,4% [-12,2; +1,2]** |
| 15% | -10,9% | -6,3% [-14,1; +1,5] |
| 10% | -11,3% | -11,4% [-19,7; -2,4] |

Pengaruhnya pada seluruh periode, dengan aturan modal sekarang (Rp1.000.000, 10% / 20%):

| Liga (musim) | ROI datar tanpa batas | Dengan batas 20% | Rata-rata modal akhir tanpa batas | Dengan batas 20% | Musim terburuk dengan batas | Musim untung |
|---|---|---|---|---|---|---|
| EPL (10) | -16,0% | -12,0% | Rp633.017 | Rp869.329 | Rp745.472 | 2 / 1 |
| Championship (10) | -7,3% | -4,3% | Rp699.511 | Rp865.875 | Rp544.231 | 2 / 2 |
| La Liga (10) | -15,3% | -8,9% | Rp534.628 | Rp912.843 | Rp750.029 | 0 / 3 |
| NBA (11) | -3,7% | -4,4% | Rp409.118 | Rp531.230 | Rp180.355 | 2 / 0 |
| Semua (41) | - | - | Rp565.167 | Rp788.390 | Rp180.355 | 6 / 6 |

- Batas ini rem, bukan sumber untung. Sebagian besar perbaikan sisa modal berasal dari taruhan yang lebih sedikit dan lebih kecil.
- Pada NBA ROI-nya tidak membaik (edge besar tidak lebih buruk daripada edge kecil), dan tidak ada musim yang untung. Batasnya tetap dipakai untuk semua liga agar aturannya sederhana.
- Interval 95% pada periode uji masih mencakup nol di satu sisi dan rugi 12% di sisi lain, jadi besarnya perbaikan tidak pasti.

### Akurasi peluang terhadap closing line

Selisih Brier = model - closing; positif berarti model lebih buruk.

| Dataset / model | Seluruh periode [95%] | Periode uji [95%] |
|---|---|---|
| EPL, Poisson | +0,0121 [+0,0082; +0,0159] | +0,0140 [+0,0083; +0,0194] |
| EPL, Elo | +0,0177 [+0,0135; +0,0218] | +0,0190 [+0,0124; +0,0252] |
| EPL, logistik | +0,0222 [+0,0170; +0,0272] | +0,0233 [+0,0162; +0,0304] |
| NBA, Elo | +0,0224 [+0,0192; +0,0257] | +0,0268 [+0,0214; +0,0321] |
| NBA, logistik | +0,0194 [+0,0163; +0,0224] | +0,0221 [+0,0171; +0,0270] |
| EPL pra-laga, Poisson | +0,0070 [-0,0091; +0,0232] | sama |
| EPL pra-laga, Elo | +0,0026 [-0,0162; +0,0207] | sama |
| EPL pra-laga, logistik | +0,0062 [-0,0132; +0,0261] | sama |

Pada sampel pra-laga, selisihnya belum bisa dibedakan dari nol karena laganya sedikit.

### Stake datar dan pembanding tanpa model

Pembanding "semua pilihan" mempertaruhkan 1 unit pada setiap hasil yang mungkin (`--baseline`).

| Dataset | Margin rata-rata | ROI semua pilihan | Poisson | Elo | Logistik |
|---|---|---|---|---|---|
| EPL closing | 6,94% | -10,07% | -16,0% [-23,5; -8,4] | -19,1% [-26,5; -11,8] | -17,1% [-22,6; -11,7] |
| NBA | 3,79% | -3,33% | - | -3,7% [-6,7; -0,7] | -3,6% [-6,8; -0,3] |
| EPL pra-laga | 4,40% | -0,81% | +19,1% [-15,1; 56,1] | +15,5% [-16,5; 52,7] | +9,3% [-18,0; 39,3] |

Pilihan model tidak lebih baik daripada bertaruh asal pada EPL closing maupun NBA.

Model juga terlalu yakin pada laga yang dipilihnya:

| Dataset / model | Peluang menurut model | Peluang menurut pasar | Yang benar-benar terjadi |
|---|---|---|---|
| EPL, Poisson | 33,6% | 26,9% | 25,6% |
| EPL, Elo | 30,5% | 22,9% | 21,3% |
| EPL, logistik | 44,5% | 35,3% | 32,6% |
| NBA, Elo | 52,1% | 41,0% | 41,2% |
| NBA, logistik | 45,8% | 35,4% | 35,8% |

Selisih "model vs pasar" yang terlihat seperti edge ternyata kesalahan model.

### CLV pada data pra-laga

CLV taruhan model +0,09% s.d. +0,22%, sedangkan rata-rata semua pilihan -0,06%. CLV fair taruhan model -5,0% s.d. -5,8%, setara rata-rata semua pilihan (-5,0%). Artinya model tidak mampu mendahului pergerakan harga secara berarti.

### Kalibrasi

Kolom berisi: peluang prediksi rata-rata / frekuensi nyata (jumlah amatan).

**EPL 2005-2015 (dalam %)**

| Poisson | Elo | logistik | Closing |
|---|---|---|---|
| 7 / 5 (371) | 9 / 6 (121) | 6 / 10 (717) | 7 / 5 (538) |
| 16 / 15 (1467) | 16 / 12 (1284) | 16 / 18 (1732) | 16 / 14 (1522) |
| 25 / 25 (3922) | 25 / 25 (4630) | 25 / 26 (3587) | 26 / 26 (4199) |
| 34 / 33 (1849) | 35 / 34 (1481) | 34 / 33 (1345) | 35 / 33 (1302) |
| 45 / 46 (1156) | 45 / 45 (1416) | 45 / 44 (1020) | 45 / 44 (1153) |
| 55 / 55 (904) | 55 / 58 (916) | 55 / 47 (881) | 55 / 58 (796) |
| 65 / 71 (492) | 65 / 73 (469) | 65 / 64 (647) | 65 / 68 (515) |
| 74 / 77 (295) | 74 / 80 (219) | 75 / 73 (465) | 75 / 78 (381) |
| 83 / 84 (91) | 82 / 75 (12) | 83 / 79 (143) | 83 / 84 (141) |
| 93 / 100 (1) | - | 92 / 55 (11) | 91 / 100 (1) |
| ECE 1,0% | ECE 1,7% | ECE 2,2% | ECE 1,2% |

**NBA (dalam %)**

| Elo | logistik | Closing |
|---|---|---|
| 8 / 11 (605) | 8 / 9 (317) | 7 / 8 (805) |
| 15 / 21 (2248) | 16 / 18 (1725) | 15 / 18 (2133) |
| 25 / 29 (3143) | 25 / 27 (3020) | 25 / 26 (3166) |
| 35 / 39 (3820) | 35 / 36 (4098) | 35 / 36 (3869) |
| 45 / 46 (4003) | 45 / 45 (4659) | 44 / 45 (3711) |
| 55 / 54 (4003) | 55 / 55 (4659) | 55 / 54 (3981) |
| 65 / 61 (3820) | 65 / 64 (4098) | 65 / 64 (3869) |
| 75 / 71 (3143) | 75 / 73 (3020) | 75 / 74 (3166) |
| 85 / 79 (2248) | 84 / 82 (1725) | 85 / 82 (2133) |
| 92 / 89 (605) | 92 / 91 (317) | 93 / 92 (805) |
| ECE 3,1% | ECE 0,9% | ECE 1,2% |

**EPL pra-laga 2015-16 (dalam %)**

| Poisson | Elo | logistik | Closing |
|---|---|---|---|
| 9 / 12 (8) | 10 / 0 (1) | 8 / 23 (13) | 8 / 8 (12) |
| 16 / 19 (88) | 17 / 12 (80) | 16 / 20 (106) | 16 / 18 (83) |
| 25 / 28 (257) | 24 / 29 (261) | 25 / 25 (231) | 26 / 30 (266) |
| 34 / 33 (94) | 35 / 35 (110) | 35 / 37 (94) | 34 / 29 (103) |
| 44 / 39 (80) | 45 / 42 (83) | 45 / 44 (77) | 45 / 39 (71) |
| 54 / 51 (57) | 54 / 44 (52) | 54 / 41 (56) | 55 / 53 (47) |
| 65 / 53 (32) | 65 / 59 (37) | 64 / 66 (35) | 65 / 54 (35) |
| 75 / 75 (16) | 72 / 89 (9) | 74 / 65 (20) | 75 / 87 (15) |
| 82 / 100 (1) | - | 81 / 100 (1) | 81 / 100 (1) |
| ECE 3,6% | ECE 4,2% | ECE 3,1% | ECE 4,3% |

Elo NBA terlalu ekstrem di kedua ujung. Logistik EPL meleset di bin tengah dan atas. Poisson dan Elo EPL kurang yakin pada favorit. Logistik NBA dan Poisson EPL terkalibrasi setara closing line, tetapi kalibrasi yang baik bukan berarti ada edge: Brier closing tetap lebih rendah. Pada NBA, closing line sendiri punya sedikit bias di ujung (underdog menang lebih sering daripada peluangnya).

### Per musim

"ROI datar" tanpa bankroll. "ROI bawaan" memakai bankroll baru Rp10 juta tiap musim (model tetap dilatih dengan seluruh riwayat sebelumnya).

**EPL closing**

| Musim | Laga | ROI datar Poisson [95%] | ROI datar Elo [95%] | ROI datar logistik [95%] | ROI bawaan Poisson | ROI bawaan Elo | ROI bawaan logistik | Brier Poisson / Elo / logistik / closing |
|---|---|---|---|---|---|---|---|---|
| 2004-05 | 120 | +21,1% [-20,7%; +59,4%] | -25,6% [-63,6%; +6,5%] | +4,1% [-34,7%; +45,4%] | +0,7% | -24,1% | -15,1% | 0,588 / 0,619 / 0,669 / 0,596 |
| 2005-06 | 379 | -31,5% [-48,8%; -12,2%] | -26,5% [-44,5%; -8,3%] | -23,9% [-36,9%; -10,8%] | -20,7% | -19,6% | -21,4% | 0,574 / 0,571 / 0,576 / 0,551 |
| 2006-07 | 379 | +0,1% [-24,8%; +25,4%] | -25,5% [-44,7%; -4,9%] | -11,5% [-29,6%; +9,0%] | -3,2% | -22,0% | -8,3% | 0,588 / 0,595 / 0,596 / 0,577 |
| 2007-08 | 356 | -22,8% [-44,7%; +1,2%] | -36,9% [-53,4%; -18,8%] | -17,4% [-32,5%; -1,7%] | -23,1% | -42,7% | -19,4% | 0,556 / 0,568 / 0,566 / 0,542 |
| 2008-09 | 380 | -21,4% [-41,9%; +0,4%] | -28,3% [-46,5%; -9,2%] | -7,5% [-25,3%; +11,7%] | -11,2% | -24,9% | -5,7% | 0,573 / 0,575 / 0,573 / 0,569 |
| 2009-10 | 380 | -22,7% [-42,5%; -1,5%] | -28,1% [-49,2%; -5,8%] | -24,3% [-38,4%; -8,8%] | -17,6% | -43,0% | -27,8% | 0,557 / 0,563 / 0,569 / 0,549 |
| 2011-12 | 380 | -7,3% [-32,2%; +18,6%] | +0,2% [-27,0%; +31,9%] | -15,3% [-30,8%; +0,1%] | -22,9% | -5,1% | -18,6% | 0,593 / 0,599 / 0,605 / 0,581 |
| 2012-13 | 380 | -23,6% [-45,1%; +0,0%] | -17,6% [-39,4%; +4,9%] | -30,5% [-48,2%; -12,1%] | -27,7% | -29,9% | -29,6% | 0,584 / 0,594 / 0,602 / 0,569 |
| 2013-14 | 380 | -17,4% [-41,8%; +7,8%] | +2,1% [-23,1%; +28,8%] | -17,2% [-33,9%; -0,2%] | -27,1% | -14,2% | -13,6% | 0,559 / 0,560 / 0,557 / 0,543 |
| 2014-15 | 380 | -6,8% [-27,1%; +16,2%] | -10,9% [-31,4%; +10,6%] | -11,0% [-26,7%; +5,1%] | -22,8% | -12,2% | -16,0% | 0,588 / 0,591 / 0,596 / 0,575 |

**NBA**

| Musim | Laga | ROI datar Elo [95%] | ROI datar logistik [95%] | ROI bawaan Elo | ROI bawaan logistik | Brier Elo / logistik / closing |
|---|---|---|---|---|---|---|
| 2011-12 | 1008 | -13,4% [-24,8%; -2,0%] | -10,6% [-22,5%; +1,3%] | -18,9% | -17,2% | 0,426 / 0,428 / 0,403 |
| 2012-13 | 1305 | -5,4% [-14,9%; +4,5%] | -9,7% [-19,7%; +1,3%] | -4,4% | -4,5% | 0,413 / 0,411 / 0,396 |
| 2013-14 | 1317 | -5,3% [-15,2%; +4,8%] | -7,8% [-18,1%; +2,7%] | -4,5% | -4,7% | 0,425 / 0,422 / 0,407 |
| 2014-15 | 1310 | -4,9% [-14,0%; +4,6%] | -4,3% [-14,0%; +5,9%] | +3,1% | +1,0% | 0,414 / 0,413 / 0,393 |
| 2015-16 | 1315 | -7,8% [-17,1%; +1,6%] | -7,2% [-17,4%; +3,2%] | -1,9% | -7,3% | 0,403 / 0,402 / 0,387 |
| 2016-17 | 1308 | +0,5% [-10,6%; +12,0%] | +4,3% [-7,2%; +17,6%] | +0,5% | +3,6% | 0,442 / 0,437 / 0,422 |
| 2017-18 | 1311 | -9,1% [-18,3%; +0,2%] | -9,5% [-19,6%; +0,8%] | -5,4% | -12,6% | 0,431 / 0,432 / 0,406 |
| 2018-19 | 1311 | -4,0% [-15,2%; +7,1%] | -3,2% [-15,3%; +8,6%] | -13,5% | -13,1% | 0,433 / 0,429 / 0,409 |
| 2019-20 | 1142 | +8,9% [-2,3%; +20,4%] | +9,0% [-3,1%; +21,8%] | +8,5% | +4,7% | 0,445 / 0,441 / 0,424 |
| 2020-21 | 1170 | +4,6% [-3,4%; +12,9%] | +0,3% [-8,6%; +9,7%] | +4,4% | -5,6% | 0,463 / 0,454 / 0,433 |
| 2021-22 | 1322 | -8,2% [-16,6%; +0,5%] | -3,3% [-13,0%; +6,9%] | -12,5% | -9,3% | 0,452 / 0,444 / 0,419 |

EPL pra-laga hanya satu musim (lihat tabel di atas). Musim EPL 2010-11 (2 laga) tidak ditampilkan.

Beberapa musim NBA positif (misalnya 2019-20), tetapi intervalnya mencakup nol dan tidak bertahan sampai 2021-22.

## Sensitivitas min_edge

ROI datar periode uji, bobot model 1:

| Dataset / model | 0,04 | 0,06 | 0,08 | 0,10 | 0,15 |
|---|---|---|---|---|---|
| EPL, Poisson | -13,5% | -13,5% | -12,8% | -15,9% | -24,9% |
| EPL, Elo | -6,5% | -5,1% | -6,0% | -9,0% | -11,2% |
| EPL, logistik | -18,4% | -18,0% | -17,5% | -19,7% | -18,5% |
| NBA, Elo | -1,7% | -1,1% | -1,4% | -1,5% | -1,6% |
| NBA, logistik | -1,6% | -1,4% | -2,1% | -1,8% | -2,1% |

Menaikkan ambang tidak memunculkan profit.

## Campuran model + pasar (shrinkage)

Bagian ini membahas EPL dan NBA. Bobot terbaik menurut log loss periode tuning adalah w = 0 untuk semua model pada keduanya. Brier periode uji membaik monoton saat bobot model diturunkan (kecuali selisih yang praktis nol pada NBA logistik di w = 0,1).

Bila `min_edge` dan w dipilih berdasarkan ROI tuning (minimal 100 taruhan EPL, 300 NBA):

| Dataset / model | w, min_edge terpilih | ROI tuning | ROI uji [95%] |
|---|---|---|---|
| EPL, Poisson | 0,5 / 0,04 | -17,5% | -21,5% [-37,8; -4,0] |
| EPL, Elo | 0,25 / 0,04 | -18,7% | -28,0% [-55,0; +1,1] |
| EPL, logistik | 0,25 / 0,04 | -6,1% | -28,6% [-49,6; -6,7] |
| NBA, Elo | 0,25 / 0,10 | +16,7% | -4,1% [-22,3; +14,8] |
| NBA, logistik | 0,25 / 0,10 | +19,1% | -1,6% [-19,3; +17,7] |

Baris NBA adalah contoh overfit: tampak sangat untung saat tuning, lalu rugi saat diuji.

Parameter tuning EPL 2005-2010 yang diterapkan ke 2015-16:

| Model | Taruhan | ROI [95%] |
|---|---|---|
| Poisson | 99 | +12,6% [-30,4; +60,3] |
| Elo | 50 | +35,5% [-18,4; +96,4] |
| Logistik | 52 | +41,7% [-9,2; +97,2] |

Sampelnya terlalu kecil; semua interval mencakup nol.

## Skenario optimistis: odds tertinggi

EPL 2005-2015, bertaruh pada odds closing tertinggi antar bandar (118 kutipan mustahil diganti rata-rata):

| Model | Seluruh periode [95%] | Periode uji [95%] |
|---|---|---|
| Poisson | -6,4% [-13,3; +0,7] | -1,7% [-12,3; +9,9] |
| Elo | -9,1% [-16,2; -2,0] | +3,5% [-9,0; +16,0] |
| Logistik | -9,7% [-15,2; -3,7] | -12,0% [-20,3; -3,6] |

CLV terhadap rata-rata closing memang positif (+8% s.d. +11%), tetapi itu akibat memilih harga terbaik, bukan keahlian model: CLV fair sekitar nol. Harga tertinggi juga belum tentu bisa diambil, dan penulis dataset melaporkan akunnya dibatasi bandar.

## Liga Champions (model antarliga)

### Laga 1X2, 2007-2015

Seribu laga dengan odds rata-rata closing dari dataset Kaggle yang sama. Tiap tanggal diprediksi dengan model yang hanya dilatih pada laga sebelumnya. Setelan model dipilih pada 2007-2011, lalu diuji pada 2011-2015. Dua model pembanding memakai data latih yang sama.

| Model | Log loss | Brier | Taruhan (stake datar) | ROI (galat baku) |
|---|---|---|---|---|
| Antarliga (dipakai) | 0,9304 | 0,5494 | 665 | -13,6% (6,8%) |
| Poisson biasa | 0,9563 | 0,5668 | 785 | -12,0% (7,0%) |
| Elo | 0,9773 | 0,5808 | 825 | -22,1% (6,6%) |
| Pasar (closing tanpa margin) | 0,9107 | 0,5374 | - | - |

| Periode, model antarliga | Log loss model / pasar | ROI (galat baku) |
|---|---|---|
| 2007-2011 (pemilihan setelan) | 0,9382 / 0,9302 | -10,4% (9,6%) |
| 2011-2015 (uji) | 0,9225 / 0,8913 | -16,6% (9,6%) |

Model antarliga lebih akurat daripada Elo dan Poisson biasa, tetapi tetap kalah dari pasar. Edge besar yang muncul pada laga Liga Champions karena itu lebih mungkin kesalahan model.

### Prediksi juara, 2024/25 dan 2025/26

Simulasi yang sama dijalankan seolah-olah pada beberapa tanggal di dua musim format baru. Juara kedua musim itu Paris Saint-Germain.

| Dilihat pada | 2024/25: favorit model | PSG | 2025/26: favorit model | PSG |
|---|---|---|---|---|
| 1 Januari | Liverpool 28% | 1,5% | Arsenal 26% | 8,8% |
| Fase liga selesai | Liverpool 26% | 2,9% | Arsenal 27% | 6,0% |
| Perempat final selesai | Arsenal 37% | 19,8% | Arsenal 42% | 18,2% |
| Menjelang final | PSG 54% | 54,0% | Arsenal 60% | 39,9% |

Brier rata-rata peluang lolos ke semua babak, dilihat pada 1 Januari: 0,0749, dibanding 0,0867 bila semua klub dianggap sama kuat. Jadi model menambah informasi, tetapi dua juara terlalu sedikit untuk menilai peluang juaranya, dan model meremehkan PSG pada kedua musim.

### Keterbatasan khusus

- Data musim 2025/26 hanya memuat sekitar separuh laga Belgia (160) dan Turki (144), sehingga rating klub kedua negara itu lebih tidak pasti.
- Data dimulai Juli 2024, jadi prediksi sebelum musim 2024/25 praktis tanpa riwayat dan tidak ditampilkan di tabel.
- Odds juara historis tidak tersedia, jadi ROI taruhan juara belum pernah diuji.

## Sentimen berita, Desember 2026

Pertanyaannya: apakah nilai sentimen tahu sesuatu yang tidak diketahui model skor? Diuji pada semua laga NBA, EPL, Championship, dan La Liga yang selesai selama Desember 2026.

Cara menjaga agar hasil laga tidak bocor:

- Model hanya dilatih dengan laga sebelum hari pertandingan.
- Artikelnya harus terbit dan terakhir diperbarui paling lambat sehari sebelum pertandingan, menurut tanggal setempat.
- Pertanyaan ke model keputusan dan batas 1,0 ditetapkan sebelum hasilnya dilihat.
- Di NBA, skor akhir laga muncul di artikel hanya pada satu dari 203 laga, dan itu ternyata skor laga Thunder sebelumnya.

"Berita lebih buruk" berarti nilainya 1,0 atau lebih di bawah lawannya, sama dengan aturan penolakan di aplikasi.

| Liga | Laga | Tim dengan berita lebih buruk | Menang menurut model | Nyatanya | Beda (poin) | Galat baku |
|---|---|---|---|---|---|---|
| NBA | 203 | 104 | 41,8% | 35,6% | -6,2 | 4,3 |
| EPL | 60 | 29 | 34,6% | 37,9% | +3,3 | 8,5 |
| Championship | 72 | 36 | 31,6% | 36,1% | +4,5 | 7,6 |
| La Liga | 33 | 20 | 36,5% | 15,0% | -21,5 | 10,0 |
| **Semua** | **368** | **189** | **38,2%** | **33,9%** | **-4,3** | **3,3** |

- **Belum terbukti.** Beda 4,3 poin hanya 1,3 kali galat bakunya, dan arahnya terbalik di EPL dan Championship. Karena itu sentimen hanya boleh menolak taruhan, tidak pernah menaikkan jumlahnya.
- **Saringannya cukup agresif.** Separuh laga punya selisih 1,0 atau lebih. Bila sentimen tidak berhubungan dengan pilihan model, sekitar seperempat pilihan menang akan ditolak.
- **Pilihan seri tidak disaring.** Dugaan awal bahwa seri lebih jarang bila tim unggulan juga mendapat berita lebih baik tidak terbukti: pada 53 laga seperti itu seri terjadi 37,7%, sedangkan model memperkirakan 24,9%.
- **Belum diuji terhadap odds.** Proyek ini tidak punya odds Desember, dan pasar mungkin sudah tahu beritanya. Dashboard mencatat hasil taruhan yang ditolak supaya ini bisa dijawab nanti.

## Keterbatasan

- Empat dataset panjang hanya punya closing odds. Bertaruh pada harga closing adalah ujian terberat, dan rata-rata odds bukan harga satu bandar tertentu.
- Data pra-laga hanya setengah musim (211 laga). Zona waktunya disimpulkan (Eropa Tengah), tidak didokumentasikan sumber.
- Data closing EPL, Championship, dan La Liga hanya menyimpan tanggal (kickoff diasumsikan 15.00 UTC), dan musim 2010-11 praktis tidak ada (0 sampai 2 laga).
- NBA: jam tip-off tidak ada; laga "bubble" 2020 yang berlabel 2019 di sumber sudah dikoreksi (tanpa itu terjadi kebocoran data); 10 laga bernama tim "0" dilewati, termasuk laga penentu Final, juga 1 hasil seri dan 8 odds tidak sah. Skor belum diverifikasi silang dengan sumber resmi.
- Data berakhir 2022; ISL dan musim berjalan tidak diuji.
- Banyak kombinasi dicoba, sehingga satu dua angka positif bisa muncul secara kebetulan.
- Hasil ini berlaku untuk model dengan parameter bawaan, bukan untuk semua model yang mungkin dibuat.

## Reproduksi

```powershell
.\.venv\Scripts\python.exe scripts\import_historical_odds.py --download
.\.venv\Scripts\python.exe -m edge_sim backtest --dataset epl_2005_2015_closing --soccer-model poisson
.\.venv\Scripts\python.exe -m edge_sim backtest --dataset championship_2005_2015_closing
.\.venv\Scripts\python.exe -m edge_sim backtest --dataset laliga_2005_2015_closing
.\.venv\Scripts\python.exe -m edge_sim backtest --dataset nba_2011_2022_closing --basketball-model elo
.\.venv\Scripts\python.exe scripts\analyze_historical_odds.py
.\.venv\Scripts\python.exe scripts\analyze_historical_odds.py --baseline
.\.venv\Scripts\python.exe scripts\validate_ucl.py
.\.venv\Scripts\python.exe scripts\validate_champion.py
.\.venv\Scripts\python.exe scripts\validate_sentiment.py --from 2026-12-01 --to 2026-12-31
```

`validate_ucl.py` berjalan sekitar 6 menit. `validate_champion.py` butuh data `edge_sim refresh --league UCL`. `validate_sentiment.py` butuh `PERPLEXITY_API_KEY` dan berbiaya sekitar $0,40 untuk 368 laga; jawabannya disimpan, jadi pengulangannya gratis.

Keluaran lengkap analisis tambahan: `data/datasets/_analysis/hasil.md` dan `hasil.json`.
