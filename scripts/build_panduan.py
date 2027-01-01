"""Membuat docs/Panduan-Algoritma.docx. Semua angka contoh dihitung kode di src/edge_sim.

Butuh python-docx (hanya untuk skrip ini):  pip install python-docx
Jalankan dari akar proyek:                  python scripts/build_panduan.py
Di Windows dengan Microsoft Word, tambahkan --finalize untuk mengisi daftar isi
(dan --pdf <berkas> untuk memeriksa tata letak).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.opc.constants import RELATIONSHIP_TYPE  # noqa: E402
from docx.oxml import OxmlElement, parse_xml  # noqa: E402
from docx.oxml.ns import nsdecls, qn  # noqa: E402
from docx.shared import Cm, Pt, RGBColor  # noqa: E402

from edge_sim.backtest.engine import BacktestResult, BetRecord, run_backtest  # noqa: E402
from edge_sim.common.config import load_settings  # noqa: E402
from edge_sim.common.schemas import Candidate, Decision, Match, NewsSignal, Sport  # noqa: E402
from edge_sim.data_sources.csv_dataset import load_dataset  # noqa: E402
from edge_sim.decision.engine import DecisionEngine  # noqa: E402
from edge_sim.decision.kelly import kelly_fraction, stake_fraction  # noqa: E402
from edge_sim.decision.risk import DayState  # noqa: E402
from edge_sim.evaluation.metrics import brier, calibration, log_loss, max_drawdown, summarize  # noqa: E402
from edge_sim.evaluation.report import plot_bankroll, plot_calibration  # noqa: E402
from edge_sim.models.base import model_confidence, training_window  # noqa: E402
from edge_sim.models.elo import EloRatings, expected_score, three_way  # noqa: E402
from edge_sim.models.logistic import LogisticModel  # noqa: E402
from edge_sim.models.poisson import PoissonModel, outcome_probabilities, score_matrix  # noqa: E402
from edge_sim.odds.edge import edge  # noqa: E402
from edge_sim.odds.margin import (implied_probabilities, overround,  # noqa: E402
                                  remove_margin_proportional, shin)
from edge_sim.odds.news_adjust import apply_shift, news_shift  # noqa: E402

CFG = load_settings(ROOT / "config.yaml")
ACCENT = RGBColor(0x1F, 0x5C, 0x73)
GREY = RGBColor(0x55, 0x55, 0x55)
UTC = timezone.utc
T0 = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


def pct(v, d=2):
    return f"{v * 100:.{d}f}%"


def num(v, d=4):
    return f"{v:.{d}f}"


def rp(v):
    return ("-" if v < 0 else "") + "Rp" + f"{abs(v):,.0f}".replace(",", ".")


# ------------------------------------------------------------ rumus (OMML asli Word)
def R(t):
    return f'<m:r><w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/></w:rPr><m:t xml:space="preserve">{escape(str(t))}</m:t></m:r>'


def W(t):  # teks tegak (nama fungsi / kata)
    return f'<m:r><m:rPr><m:nor/></m:rPr><w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/></w:rPr><m:t xml:space="preserve">{escape(str(t))}</m:t></m:r>'


def _x(x):
    if isinstance(x, (list, tuple)):
        return "".join(_x(i) for i in x)
    return x if x.startswith("<m:") else R(x)


def F(a, b):
    return f"<m:f><m:num>{_x(a)}</m:num><m:den>{_x(b)}</m:den></m:f>"


def SB(a, b):
    return f"<m:sSub><m:e>{_x(a)}</m:e><m:sub>{_x(b)}</m:sub></m:sSub>"


def SP(a, b):
    return f"<m:sSup><m:e>{_x(a)}</m:e><m:sup>{_x(b)}</m:sup></m:sSup>"


def D(a, beg="(", end=")"):
    return f'<m:d><m:dPr><m:begChr m:val="{beg}"/><m:endChr m:val="{end}"/></m:dPr><m:e>{_x(a)}</m:e></m:d>'


def SQ(a):
    return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{_x(a)}</m:e></m:rad>'


def SUM(sub, sup, body):
    hide = "" if sup else '<m:supHide m:val="1"/>'
    return (f'<m:nary><m:naryPr><m:chr m:val="∑"/><m:limLoc m:val="undOvr"/>{hide}</m:naryPr>'
            f"<m:sub>{_x(sub)}</m:sub><m:sup>{_x(sup) if sup else ''}</m:sup><m:e>{_x(body)}</m:e></m:nary>")


# ------------------------------------------------------------ elemen dokumen
class Doc:
    def __init__(self):
        self.d = Document()
        s = self.d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.2)
        s.top_margin = s.bottom_margin = Cm(2.0)
        st = self.d.styles
        st["Normal"].font.name = "Calibri"
        st["Normal"].font.size = Pt(11)
        st["Normal"].paragraph_format.space_after = Pt(6)
        st["Normal"].paragraph_format.line_spacing = 1.1
        for name, size in (("Title", 24), ("Heading 1", 15), ("Heading 2", 12.5)):
            style = st[name]
            style.font.name = "Calibri"
            style.font.size = Pt(size)
            style.font.color.rgb = ACCENT
            fonts = style.element.rPr.rFonts
            for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                fonts.attrib.pop(qn(attr), None)
            style.paragraph_format.keep_with_next = True
        st["Heading 1"].paragraph_format.space_before = Pt(16)
        st["Heading 2"].paragraph_format.space_before = Pt(10)
        foot = s.footer.paragraphs[0]
        foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = foot.add_run("Panduan Algoritma · Mode simulasi · Halaman ")
        run.font.size, run.font.color.rgb = Pt(9), GREY
        self.field(foot, "PAGE", "1")

    @staticmethod
    def field(paragraph, code, placeholder):
        def char(kind):
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
            return el

        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = f" {code} "
        text = OxmlElement("w:t")
        text.text = placeholder
        for item in (char("begin"), instr, char("separate"), text, char("end")):
            run = paragraph.add_run()
            run.font.size = Pt(9)
            run._r.append(item)

    def h1(self, t):
        return self.d.add_heading(t, 1)

    def h2(self, t):
        return self.d.add_heading(t, 2)

    def p(self, t, bold_lead=None, keep=False):
        par = self.d.add_paragraph()
        if bold_lead:
            par.add_run(bold_lead + " ").bold = True
        par.add_run(t)
        par.paragraph_format.keep_with_next = keep
        return par

    def bullets(self, items, style="List Bullet"):
        for item in items:
            self.d.add_paragraph(item, style=style)

    def eq(self, *parts, keep=False):
        par = self.d.add_paragraph()
        par.paragraph_format.keep_with_next = keep
        par._p.append(parse_xml(f'<m:oMathPara {nsdecls("m", "w")}><m:oMath>{_x(list(parts))}</m:oMath></m:oMathPara>'))

    def table(self, header, rows, widths, note=None):
        t = self.d.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, row in enumerate([header] + rows):
            cells = t.rows[0].cells if i == 0 else t.add_row().cells
            for j, value in enumerate(row):
                cells[j].width = Cm(widths[j])
                par = cells[j].paragraphs[0]
                par.paragraph_format.space_after = Pt(0)
                par.paragraph_format.keep_with_next = i < len(rows)
                run = par.add_run(str(value))
                run.font.size = Pt(9.5)
                if j:
                    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                if i == 0:
                    run.bold = True
                    run.font.color.rgb = RGBColor(255, 255, 255)
                    cells[j]._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:fill="1F5C73"/>'))
        for j, col in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
            col.set(qn("w:w"), str(int(widths[j] * 567)))
        trpr = t.rows[0]._tr.get_or_add_trPr()
        trpr.append(OxmlElement("w:tblHeader"))
        for row in t.rows:
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        after = self.d.add_paragraph()
        after.paragraph_format.space_after = Pt(4)
        if note:
            run = after.add_run(note)
            run.font.size, run.font.color.rgb = Pt(9), GREY
        else:
            after.paragraph_format.line_spacing = 0.8

    def code(self, text):
        par = self.d.add_paragraph()
        run = par.add_run(text)
        run.font.name, run.font.size, run.font.color.rgb = "Consolas", Pt(9), GREY

    def link(self, paragraph, url):
        rid = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
        h = OxmlElement("w:hyperlink")
        h.set(qn("r:id"), rid)
        h.append(parse_xml(f'<w:r {nsdecls("w")}><w:rPr><w:color w:val="1F5C73"/><w:u w:val="single"/></w:rPr>'
                           f"<w:t>{escape(url)}</w:t></w:r>"))
        paragraph._p.append(h)


# ------------------------------------------------------------ isi
def candidate(i, p, odds, conf=0.9):
    return Candidate(
        match_id=f"CONTOH:{i}", league="EPL", sport=Sport.SOCCER, kickoff=T0 + timedelta(hours=i),
        home_team=f"Tim {chr(64 + i)}", away_team="Lawan", selection="home", odds=odds, p_model=p,
        p_model_base=p, p_market=1 / odds, confidence=conf, news_shift=0.0, model="contoh",
    )


def build(out: Path, work: Path) -> None:
    data = load_dataset(ROOT / "data" / "sample")
    doc = Doc()
    d = doc.d
    d.add_paragraph("Panduan Belajar Algoritma", style="Title")
    doc.p("Sports Odds Edge Simulator: dari odds bandar sampai evaluasi backtest")
    doc.p("Proyek ini hanya bekerja dalam mode simulasi dengan modal virtual dan tidak memasang taruhan ke bandar. "
          "Semua angka contoh dihitung oleh kode di src/edge_sim saat dokumen dibuat (skrip scripts/build_panduan.py). "
          "Angka desimal ditulis dengan titik, sama seperti di aplikasi.", "Baca dulu.")
    doc.p("Dataset bawaan di data/sample bersifat sintetis: tim fiktif, dan kekuatan tim, dampak cedera, serta perilaku "
          "pasar ditentukan generatornya sendiri. Hasil pada data itu berguna untuk memahami mekanisme, tetapi BUKAN "
          "bukti adanya edge di pasar nyata. Uji pada data nyata (bagian 15) menunjukkan model ini rugi.", "Penting.")
    toc = d.add_paragraph()
    toc.add_run("Daftar isi").bold = True
    toc.paragraph_format.keep_with_next = True
    doc.field(d.add_paragraph(), 'TOC \\o "1-1" \\h \\z', "Perbarui daftar isi: klik kanan lalu Update Field.")

    # 1
    doc.h1("1. Alur besar dari odds ke keputusan")
    doc.bullets([
        "Ambil odds desimal, lalu hapus margin bandar untuk memperoleh peluang pasar.",
        "Model (Poisson, Elo, atau regresi logistik) memberi peluang sendiri dari riwayat pertandingan.",
        "Sinyal berita boleh menggeser peluang paling banyak 3 poin persen.",
        "Hitung edge terhadap odds, lalu tentukan stake virtual dengan Kelly pecahan dan batas risiko.",
        "Setelah laga selesai, ukur CLV, ROI, drawdown, Brier, dan kalibrasi.",
    ], "List Number")
    doc.p("Keputusan dibuat kode deterministik. LLM hanya dipakai News Agent untuk membaca berita; ia tidak "
          "menghitung odds, peluang, atau stake.")

    # 2
    prices = [2.10, 3.40, 3.60]
    long_prices = [1.30, 5.50, 10.00]
    doc.h1("2. Implied probability dan margin bandar")
    doc.p("Odds desimal o berarti stake 1 unit dibayar o unit bila menang (termasuk stake). Peluang tersirat adalah "
          "kebalikannya. Jumlah peluang tersirat seluruh hasil biasanya di atas 1; kelebihannya disebut margin "
          "atau overround [1][2].")
    doc.eq(SB("π", "i"), "=", F("1", SB("o", "i")), ",   B=", SUM("i", "", SB("π", "i")), ",   ", W("margin"), "=B−1")
    imp = implied_probabilities(prices)
    doc.p(f"Contoh 1X2 dengan odds tuan rumah {prices[0]:.2f}, seri {prices[1]:.2f}, tamu {prices[2]:.2f}: "
          f"peluang tersirat {', '.join(pct(v) for v in imp)}; jumlahnya {pct(sum(imp))}, margin {pct(overround(prices))}.")
    doc.h2("Metode proporsional")
    doc.eq(SB("p", "i"), "=", F(SB("π", "i"), "B"))
    doc.p("Margin dibagi sebanding dengan peluang tersirat. Sederhana, tetapi tidak memperhitungkan bahwa margin "
          "bisa lebih berat pada longshot (peluang kecil). "
          "Studi Štrumbelj menemukan peluang Shin secara umum lebih akurat daripada normalisasi proporsional [2].")
    doc.h2("Metode Shin")
    doc.p("Shin memodelkan bandar yang melindungi diri dari sebagian petaruh berinformasi, dengan porsi z [1]. "
          "Nilai z dicari dengan pencarian biner sampai jumlah peluang sama dengan 1 (fungsi shin di odds/margin.py).",
          keep=True)
    doc.eq(SB("p", "i"), "=", F([SQ([SP("z", "2"), "+4", D("1−z"), F(SP(SB("π", "i"), "2"), "B")]), "−z"],
                                ["2", D("1−z")]), ",   ", SUM("i", "", SB("p", "i")), "=1")
    rows = []
    for label, odds in (("A", prices), ("B", long_prices)):
        z, sp = shin(odds)
        pp = remove_margin_proportional(odds)
        for name, o, a, b in zip(("tuan rumah", "seri", "tamu"), odds, pp, sp):
            rows.append([f"{label}: {name}", f"{o:.2f}", pct(1 / o), pct(a), pct(b)])
    za, zb = shin(prices)[0], shin(long_prices)[0]
    doc.table(["Pasar: hasil", "Odds", "Tersirat", "Proporsional", "Shin"], rows, [5.0, 2.0, 2.8, 3.2, 2.8],
              f"z pasar A = {num(za)}; z pasar B = {num(zb)}; margin B = {pct(overround(long_prices))}.")
    doc.p("Pada pasar B (ada favorit kuat), Shin memberi favorit peluang lebih tinggi dan longshot lebih rendah "
          "daripada proporsional. Default proyek: odds.margin_method: shin.")

    # 3
    ecfg = CFG.model.elo_soccer
    elo = EloRatings(ecfg)
    elo.ratings.update({"A": 1600.0, "B": 1500.0})
    diff = 1600 + ecfg.home_advantage - 1500
    e = expected_score(diff)
    probs3 = three_way(e, 0.26)
    match = Match(match_id="x", league="EPL", sport=Sport.SOCCER, kickoff=T0, home_team="A", away_team="B",
                  home_score=1, away_score=2)
    elo.update(match)
    doc.h1("3. Rating Elo")
    doc.p("Setiap tim punya satu angka kekuatan (awal 1500). Selisih rating ditambah keunggulan kandang H diubah "
          "menjadi skor harapan; setelah laga, rating digeser sebanding dengan kejutan hasilnya [3][4].", keep=True)
    doc.eq("E=", F("1", ["1+", SP("10", ["−", F("Δ", "400")])]), ",   Δ=", SB("R", W("home")), "+H−", SB("R", W("away")))
    doc.eq(SB(SP("R", "′"), W("home")), "=", SB("R", W("home")), "+K", D("S−E"), ",   ",
           SB(SP("R", "′"), W("away")), "=", SB("R", W("away")), "−K", D("S−E"))
    doc.p(f"S bernilai 1 (menang), 0.5 (seri), atau 0 (kalah). Untuk sepak bola K = {ecfg.k:g}, H = {ecfg.home_advantage:g}. "
          f"Contoh: rating tuan rumah 1600 dan tamu 1500, sehingga Δ = {diff:g} dan E = {num(e)}. Tuan rumah kalah 1-2, "
          f"maka rating barunya {elo.ratings['A']:.2f} dan tamu {elo.ratings['B']:.2f}.")
    doc.p("Elo hanya menghasilkan skor harapan, jadi proyek ini memecahnya menjadi tiga hasil. Peluang seri "
          "tertinggi saat laga seimbang:", keep=True)
    doc.eq(SB("p", W("draw")), "=b⋅4E", D("1−E"), ",   ", SB("p", W("home")), "=E−", F(SB("p", W("draw")), "2"),
           ",   ", SB("p", W("away")), "=1−E−", F(SB("p", W("draw")), "2"))
    doc.p(f"Dengan b = 0.26 (nilai awal; saat dilatih b diestimasi dari data): menang {pct(probs3['home'])}, seri "
          f"{pct(probs3['draw'])}, kalah {pct(probs3['away'])}.")
    bcfg = CFG.model.elo_basketball
    gains = []
    for margin in (1, 20):
        r = EloRatings(bcfg)
        r.update(Match(match_id="y", league="NBA", sport=Sport.BASKETBALL, kickoff=T0, home_team="A",
                       away_team="B", home_score=100 + margin, away_score=100))
        gains.append(r.ratings["A"] - 1500)
    doc.p(f"Untuk basket hanya ada dua hasil, H = {bcfg.home_advantage:g}, K = {bcfg.k:g}, dan K diperbesar menurut "
          "selisih poin m (d adalah Δ dari sudut pandang pemenang):", keep=True)
    doc.eq(SB("K", W("efektif")), "=K⋅", W("ln"), D("m+1"), "⋅", F("2.2", [W("maks"), D("0.2, 0.001d+2.2")]))
    doc.p(f"Dua tim ber-rating 1500: menang 1 poin menambah {gains[0]:.2f} poin rating, menang 20 poin menambah "
          f"{gains[1]:.2f}. Setelah jeda antarmusim, rating ditarik sebagian kembali ke 1500 "
          f"({pct(ecfg.season_regression, 0)} untuk sepak bola, {pct(bcfg.season_regression, 0)} untuk basket).")

    # 4
    lh, la, rho = 1.6, 1.1, -0.08
    plain = score_matrix(lh, la, 0.0, CFG.model.poisson.max_goals)
    dc = score_matrix(lh, la, rho, CFG.model.poisson.max_goals)
    doc.h1("4. Model Poisson dan koreksi Dixon-Coles")
    doc.p("Jumlah gol tiap tim dianggap berdistribusi Poisson; rata-ratanya dibentuk dari tingkat gol liga, "
          "kekuatan serang (α), dan kelemahan bertahan (β, makin besar makin mudah kebobolan) [5][6].", keep=True)
    doc.eq(SB("λ", W("home")), "=", SB("μ", W("home")), SB("α", "h"), SB("β", "a"), ",   ",
           SB("λ", W("away")), "=", SB("μ", W("away")), SB("α", "a"), SB("β", "h"))
    doc.eq("P", D("X=x"), "=", F([SP("e", "−λ"), SP("λ", "x")], "x!"))
    doc.p("Dixon dan Coles menambahkan faktor τ untuk empat skor rendah, karena anggapan gol kedua tim saling bebas "
          "kurang pas di sana [6]:", keep=True)
    doc.eq("P", D("x,y"), "=τ", D("x,y"), "⋅P", D(["x; ", SB("λ", W("home"))]), "⋅P", D(["y; ", SB("λ", W("away"))]), keep=True)
    doc.eq(W("τ(0,0) = "), "1−", SB("λ", "h"), SB("λ", "a"), "ρ,   ", W("τ(0,1) = "), "1+", SB("λ", "h"), "ρ", keep=True)
    doc.eq(W("τ(1,0) = "), "1+", SB("λ", "a"), "ρ,   ", W("τ(1,1) = "), "1−ρ")
    doc.p(f"Untuk skor lain τ = 1. Contoh λ tuan rumah = {lh}, λ tamu = {la}, ρ = {rho}. Matriks dihitung sampai "
          f"{CFG.model.poisson.max_goals} gol lalu dinormalisasi. Potongan skor 0 sampai 3 (dengan koreksi):", keep=True)
    doc.table(["Tuan rumah \\ tamu", "0", "1", "2", "3"],
              [[str(i)] + [pct(dc[i, j]) for j in range(4)] for i in range(4)], [4.2, 2.6, 2.6, 2.6, 2.6])
    o0, o1 = outcome_probabilities(plain), outcome_probabilities(dc)
    doc.table(["Hasil", "Poisson murni", "Dixon-Coles"],
              [[n, pct(o0[k]), pct(o1[k])] for n, k in (("Tuan rumah menang", "home"), ("Seri", "draw"), ("Tamu menang", "away"))],
              [6.0, 4.0, 4.0])
    doc.h2("Cara parameter diestimasi")
    doc.p(f"Laga lama diberi bobot lebih kecil: w = 0.5^(umur hari / {CFG.model.poisson.half_life_days:g}). "
          f"α dan β dihitung berulang dengan penyusutan ke rata-rata setara {CFG.model.poisson.prior_matches:g} laga, "
          "lalu ρ dipilih dari rentang -0.2 sampai 0.2 yang memaksimalkan likelihood berbobot. "
          "Ini pendekatan iteratif proyek, bukan optimisasi likelihood gabungan persis seperti makalah aslinya.")
    finished = [m for m in data.matches if m.league == "EPL-SIM" and m.finished]
    cutoff = datetime(2026, 1, 1, tzinfo=UTC)
    nxt = next(m for m in finished if m.kickoff >= cutoff)
    pm = PoissonModel(Sport.SOCCER, CFG.model.poisson, CFG.model.history_days).fit(finished, cutoff)
    flh, fla = pm.expected_goals(nxt.home_team, nxt.away_team)
    pred = pm.predict(nxt.home_team, nxt.away_team, nxt.kickoff)
    doc.p(f"Contoh pada data sintetis (dilatih {pm.train_size} laga EPL-SIM sebelum 1 Januari 2026): "
          f"{nxt.home_team} vs {nxt.away_team} memperoleh λ = {flh:.3f} dan {fla:.3f}, ρ = {pm.rho:.3f}, "
          f"peluang menang/seri/kalah {pct(pred.probs['home'])}, {pct(pred.probs['draw'])}, {pct(pred.probs['away'])}. "
          f"Confidence = {model_confidence(pred, Sport.SOCCER, CFG.model):.2f}.")

    # 5
    lm = LogisticModel(Sport.SOCCER, CFG.model.logistic, CFG.model.elo_soccer, CFG.model.history_days).fit(finished, cutoff)
    vec = lm.state.vector(nxt.home_team, nxt.away_team, nxt.kickoff)
    lp = lm.predict(nxt.home_team, nxt.away_team, nxt.kickoff)
    doc.h1("5. Regresi logistik (softmax)")
    doc.p("Model belajar bobot dari fitur pra-pertandingan. Tiap hasil k mendapat skor linear yang diubah menjadi "
          "peluang dengan fungsi softmax.", keep=True)
    doc.eq("P", D("y=k | x"), "=", F([W("exp"), D([SP(SB("w", "k"), "T"), "x+", SB("b", "k")])],
                                    SUM("j", "", [W("exp"), D([SP(SB("w", "j"), "T"), "x+", SB("b", "j")])])))
    doc.p("Fungsi yang diminimalkan adalah log loss ditambah penalti L2 (bias tidak dipenalti), dengan gradient "
          f"descent {CFG.model.logistic.iterations} iterasi, λ = {CFG.model.logistic.l2:g}:", keep=True)
    doc.eq("J=−", F("1", "n"), SUM("i=1", "n", [W("ln "), SB("p", "i"), D(SB("y", "i"))]), "+", F("λ", "2n"),
           SUM("k", "", SP(D(SB("w", "k"), "‖", "‖"), "2")))
    std = (vec - lm.mean) / lm.scale
    names = ["Selisih Elo / 400", "Selisih poin rata-rata 5 laga", "Selisih rata-rata margin gol 10 laga",
             "Selisih hari istirahat / 7"]
    doc.p(f"Fitur untuk laga yang sama ({nxt.home_team} vs {nxt.away_team}); kolom terstandar dihitung dari "
          "rata-rata dan simpangan baku data latih saja:", keep=True)
    doc.table(["Fitur (tuan rumah dikurangi tamu)", "Mentah", "Terstandar"],
              [[n, num(v, 3), num(s, 3)] for n, v, s in zip(names, vec, std)], [8.5, 3.0, 3.0])
    doc.p(f"Hasil: menang {pct(lp.probs['home'])}, seri {pct(lp.probs['draw'])}, kalah {pct(lp.probs['away'])}. "
          "Fitur tiap laga latih hanya dihitung dari laga sebelumnya.")

    # 6
    na = CFG.news_adjustment
    doc.h1("6. Penyesuaian berita (maksimal 3 poin persen)")
    doc.p("Tiap sinyal punya dampak I (-2 sampai 2) dan confidence c (0 sampai 1). Pergeseran ke arah tuan rumah "
          "dipotong keras pada batas, dipindahkan antara menang dan kalah, sedangkan peluang seri tetap.", keep=True)
    doc.eq("s=", W("clip"), D([f"{na.points_per_impact}", D([SB("I", "h"), SB("c", "h"), "−", SB("I", "a"), SB("c", "a")]),
                               f", −{na.max_shift}, +{na.max_shift}"]))
    base = {"home": 0.48, "draw": 0.27, "away": 0.25}
    rows = []
    for label, hi, hc, ai, ac in (("Tuan rumah kehilangan pemain", -2.0, 0.8, 0.0, 0.0),
                                  ("Berita ekstrem dua arah", -2.0, 1.0, 2.0, 1.0)):
        h = NewsSignal(match_id="x", team="A", impact=hi, confidence=hc)
        a = NewsSignal(match_id="x", team="B", impact=ai, confidence=ac)
        s = news_shift(h, a, na)
        adj = apply_shift(base, s)
        rows.append([label, f"{s * 100:+.1f} poin", pct(adj["home"], 1), pct(adj["draw"], 1), pct(adj["away"], 1)])
    doc.table(["Kasus (awal 48% / 27% / 25%)", "Geser", "Menang", "Seri", "Kalah"], rows, [6.8, 2.4, 2.3, 2.3, 2.3],
              f"Kasus kedua seharusnya {na.points_per_impact * -4 * 100:.1f} poin, tetapi dipotong ke batas.")
    doc.p("Bobot 0.015 adalah asumsi rancangan, belum dikalibrasi dengan data nyata.")

    # 7
    p, o = 0.52, 2.10
    doc.h1("7. Edge")
    doc.p("Edge adalah keuntungan harapan per 1 unit stake menurut model. Nilainya hanya sebaik peluang model: "
          "model yang terlalu percaya diri menghasilkan edge semu.", keep=True)
    doc.eq(W("edge"), "=p⋅o−1")
    doc.p(f"p = {p}, odds {o:.2f}: edge = {pct(edge(p, o))} (di atas ambang 4%). Jika odds 1.98: edge = {pct(edge(p, 1.98))}, "
          f"di bawah ambang sehingga dilewati. Perhatikan bahwa edge dihitung terhadap odds yang benar-benar dibayar, yang masih memuat margin.")
    doc.p("Edge yang lebih besar tidak berarti pilihan yang lebih baik. Pada 6.319 pilihan sepak bola di data nyata "
          "2005-2015, kenyataannya selalu dekat dengan pasar atau lebih buruk, bukan dengan model:", keep=True)
    doc.table(["Edge menurut model", "Peluang model", "Peluang pasar", "Kenyataan", "ROI datar"],
              [["4-10%", "38.3%", "33.4%", "32.7%", "-11.3%"], ["10-20%", "35.9%", "29.0%", "29.6%", "-3.8%"],
               ["20-30%", "33.1%", "24.4%", "21.0%", "-19.7%"], ["30-50%", "28.1%", "18.3%", "17.8%", "-12.4%"],
               ["di atas 50%", "24.9%", "12.7%", "7.5%", "-51.3%"]], [3.6, 2.8, 2.8, 2.6, 2.4],
              "Edge terbesar biasanya muncul pada lawan favorit kuat, karena model meremehkan favoritnya.")

    # 8
    doc.h1("8. Kelly dan fractional Kelly")
    doc.p("Kriteria Kelly memilih porsi modal yang memaksimalkan rata-rata pertumbuhan logaritmik bila peluang "
          "diketahui dengan benar [7]. Dengan b = o − 1:", keep=True)
    doc.eq("g", D("f"), "=p", W(" ln"), D("1+fb"), "+", D("1−p"), W(" ln"), D("1−f"), keep=True)
    doc.eq(SP("f", "*"), "=", F("p⋅o−1", "o−1"), ",   ", W("stake"), "=", W("min"), D([f"{CFG.risk.kelly_fraction:g}", SP("f", "*"), f", {CFG.risk.max_stake_pct:g}"]))
    rows = []
    for prob, odds in ((0.52, 2.10), (0.36, 3.00), (0.65, 1.80), (0.45, 2.00)):
        rows.append([pct(prob, 0), f"{odds:.2f}", pct(edge(prob, odds)), pct(kelly_fraction(prob, odds)),
                     pct(stake_fraction(prob, odds, CFG.risk.kelly_fraction, CFG.risk.max_stake_pct))])
    doc.table(["p model", "Odds", "Edge", "Kelly penuh", f"Stake ({CFG.risk.kelly_fraction:g}, maks {pct(CFG.risk.max_stake_pct, 0)})"], rows, [2.5, 2.2, 2.5, 3.0, 4.2],
              "Edge negatif menghasilkan Kelly 0.")
    doc.p("Seperempat Kelly dipakai karena p hanyalah perkiraan; taruhan berlebih akibat p yang salah jauh lebih "
          "merugikan daripada taruhan yang terlalu kecil [8].")

    # 9
    risk = CFG.risk
    engine = DecisionEngine(risk)
    bank = CFG.app.initial_bankroll
    cands = [candidate(i, 0.79, 1.50) for i in range(1, 5)] + [
        candidate(5, 0.50, 2.05), candidate(6, 0.79, 1.50, 0.5), candidate(7, 0.12, 14.0)]
    decisions = engine.decide(cands, DayState(date(2026, 1, 10), bank), bank, bank)
    doc.h1("9. Batas risiko")
    doc.table(["Aturan", "Nilai"],
              [["Edge minimum", pct(risk.min_edge, 0)],
               ["Edge maksimum (di atasnya, seluruh laga dilewati)", pct(risk.max_edge, 0)],
               ["Confidence minimum", f"{risk.min_confidence:.2f}"],
               ["Pengali Kelly", f"{risk.kelly_fraction:g}"], ["Maksimum per taruhan", pct(risk.max_stake_pct, 0)],
               ["Eksposur harian maksimum", pct(risk.max_daily_exposure_pct, 0)],
               ["Stop-loss harian", pct(risk.daily_stop_loss_pct, 0)],
               ["Stake minimum / pembulatan", f"{rp(risk.min_stake)} / {rp(risk.stake_rounding)}"]],
              [8.0, 5.0])
    doc.p("Edge maksimum dipilih dari laga 2005-2010, lalu diuji pada 2010-2015: kerugiannya mengecil dari 9.1% "
          "menjadi 5.4% per unit taruhan. Batas ini rem, bukan sumber untung.")
    doc.p("Selain edge maksimum, config hanya bisa memperketat batas ini, tidak bisa melonggarkannya. Confidence bukan ukuran keyakinan "
          "statistik, melainkan kecukupan data:", keep=True)
    doc.eq(W("confidence"), "=", W("min"), D(["1, ", F([W("min"), D([SB("n", "h"), ", ", SB("n", "a")])], "N")]))
    doc.p(f"dengan N = {CFG.model.full_confidence_matches.soccer} (sepak bola) atau "
          f"{CFG.model.full_confidence_matches.basketball} (basket). Simulasi satu hari dengan modal {rp(bank)}:", keep=True)
    doc.table(["Laga", "p", "Odds", "Edge", "Stake", "Keputusan"],
              [[x.home_team, pct(x.p_model, 0), f"{x.odds:.2f}", pct(x.edge, 1), rp(x.stake),
                "pasang" if x.action == "bet" else {"exposure": "lewati: eksposur", "edge": "lewati: edge",
                                                    "max_edge": "lewati: edge > maks",
                                                    "confidence": "lewati: confidence"}.get(x.reason_code, x.reason_code)]
               for x in decisions], [2.3, 1.6, 1.7, 2.0, 3.0, 4.4])
    loss = bank * risk.daily_stop_loss_pct
    stopped = engine.decide([candidate(1, 0.56, 2.10)],
                            DayState(date(2026, 1, 10), bank, realized_pnl=-loss), bank - loss, bank - loss)[0]
    doc.p(f"Bila rugi terealisasi hari itu sudah {rp(loss)} ({pct(risk.daily_stop_loss_pct, 0)} modal awal hari), "
          "taruhan berikutnya menjadi "
          f"'{stopped.action}' dengan alasan: {stopped.alasan}. Hari dihitung menurut zona {CFG.app.timezone}. "
          "Stop-loss hanya menghitung rugi dari taruhan yang sudah selesai, jadi taruhan yang masih terbuka tetap "
          "bisa kalah setelahnya.")

    # 10 CLV
    close = [2.00, 3.50, 3.90]
    fair = shin(close)[1]
    doc.h1("10. Closing Line Value (CLV)")
    doc.p("Closing odds adalah harga terakhir sebelum kickoff dan lazim dipakai sebagai perkiraan pasar yang paling "
          "kaya informasi. CLV membandingkan odds yang kita ambil dengan harga itu.", keep=True)
    doc.eq(W("CLV"), "=", F(SB("o", W("ambil")), SB("o", W("closing"))), "−1,   ",
           SB(W("CLV"), W("wajar")), "=", SB("o", W("ambil")), SB("p", W("closing")), "−1")
    doc.p(f"Ambil tuan rumah pada 2.10; closing {close[0]:.2f} / {close[1]:.2f} / {close[2]:.2f}. CLV = "
          f"{pct(2.10 / close[0] - 1)}. Peluang closing tanpa margin (Shin) {pct(fair[0])}, sehingga CLV wajar = "
          f"{pct(2.10 * fair[0] - 1)}.")
    doc.p("CLV mentah bisa positif hanya karena margin closing; CLV wajar lebih ketat dan dipakai aplikasi untuk "
          "vonis backtest. CLV bukan jaminan untung, tetapi biasanya lebih cepat memberi sinyal daripada ROI.")

    # 11 ROI dst
    def bet(stake, odds, won, equity_after):
        dec = Decision(match_id="x", market="1X2", selection="home", odds=odds, stake=stake, action="bet",
                       alasan="contoh", reason_code="ok", league="EPL", home_team="A", away_team="B", kickoff=T0,
                       edge=0.05, p_model=0.5)
        pnl = stake * (odds - 1) if won else -stake
        return BetRecord(dec, T0, None, None, 0, 0, won, pnl, T0, equity_after)

    unit = bank * 0.02  # contoh: 2% modal per taruhan
    spec = [(unit, 2.10, True), (unit, 2.40, False), (unit, 1.90, False), (unit, 3.00, False), (unit, 2.20, True)]
    equity, bets, curve = bank, [], [bank]
    for stake, odds, won in spec:
        equity += stake * (odds - 1) if won else -stake
        curve.append(equity)
        bets.append(bet(stake, odds, won, equity))
    res = BacktestResult(bank, equity, bets=bets, equity=[(T0, v) for v in curve])
    sm = summarize(res)
    doc.h1("11. ROI, hit rate, dan max drawdown")
    doc.eq(W("ROI"), "=", F(W("total laba"), W("total stake")), ",   ", W("hit rate"), "=", F(W("jumlah menang"), W("jumlah taruhan")))
    doc.eq(W("MDD"), "=", SB(W("maks"), "t"), F([SB("M", "t"), "−", SB("E", "t")], SB("M", "t")),
           ",   ", SB("M", "t"), "=", SB(W("maks"), "s≤t"), SB("E", "s"))
    doc.table(["Taruhan", "Stake", "Odds", "Hasil", "Bankroll"],
              [[i + 1, rp(s), f"{o_:.2f}", "menang" if w else "kalah", rp(curve[i + 1])]
               for i, (s, o_, w) in enumerate(spec)], [2.2, 3.2, 2.2, 2.6, 3.8])
    doc.p(f"Hit rate {pct(sm['hit_rate'], 1)}, laba {rp(sm['profit'])}, ROI {pct(sm['roi'])}, max drawdown "
          f"{pct(max_drawdown(curve))}. Interval 95% ROI dari bootstrap: {pct(sm['roi_ci_low'], 1).replace('-', chr(0x2212))} sampai "
          f"{pct(sm['roi_ci_high'], 1)}. Rentang selebar itu berarti lima taruhan tidak membuktikan apa pun. "
          "ROI membagi laba dengan total stake, berbeda dengan pertumbuhan bankroll (laba dibagi modal awal). "
          "Hit rate tinggi pada odds kecil tetap bisa rugi.")

    # 12 Brier
    probs = [{"home": 0.60, "draw": 0.25, "away": 0.15}, {"home": 0.30, "draw": 0.30, "away": 0.40},
             {"home": 0.80, "draw": 0.15, "away": 0.05}]
    outs = ["home", "draw", "away"]
    doc.h1("12. Brier score, log loss, dan kalibrasi")
    doc.p("Brier mengukur jarak kuadrat antara peluang dan kenyataan [9]. Versi multikelas yang dipakai proyek "
          "bernilai 0 (sempurna) sampai 2 (terburuk).", keep=True)
    doc.eq(W("Brier"), "=", F("1", "N"), SUM("i=1", "N", SUM("k", "", SP(D([SB("p", "ik"), "−", SB("y", "ik")]), "2"))))
    doc.eq(W("LogLoss"), "=−", F("1", "N"), SUM("i=1", "N", [W("ln "), SB("p", "i"), D(SB("y", "i"))]))
    doc.table(["Laga", "Menang", "Seri", "Kalah", "Hasil", "Brier laga"],
              [[i + 1, pct(x["home"], 0), pct(x["draw"], 0), pct(x["away"], 0),
                {"home": "menang", "draw": "seri", "away": "kalah"}[y], num(brier([x], [y]))]
               for i, (x, y) in enumerate(zip(probs, outs))], [1.6, 2.2, 2.0, 2.0, 2.4, 2.8])
    doc.p(f"Rata-rata Brier = {num(brier(probs, outs))}, log loss = {num(log_loss(probs, outs))}. Laga ketiga sangat "
          "dihukum karena yakin 80% tetapi salah.")
    doc.p("Model terkalibrasi bila dari semua prediksi sekitar 30%, kira-kira 30% benar-benar terjadi. "
          "Prediksi dikelompokkan per rentang 10 poin, lalu rata-rata peluang dibandingkan dengan frekuensi nyata. "
          f"Contoh kecil di atas menghasilkan {len(calibration(probs, outs))} kelompok, terlalu sedikit untuk dinilai.")

    # 13 leakage
    test = [m for m in finished if m.kickoff >= cutoff]
    leak_end = max(m.kickoff for m in test) + timedelta(days=1)
    leaky = PoissonModel(Sport.SOCCER, CFG.model.poisson, CFG.model.history_days).fit(finished, leak_end)
    outcomes = [m.result for m in test]
    honest_b = brier([pm.predict(m.home_team, m.away_team, m.kickoff).probs for m in test], outcomes)
    leaky_b = brier([leaky.predict(m.home_team, m.away_team, m.kickoff).probs for m in test], outcomes)
    doc.h1("13. Walk-forward dan data leakage")
    doc.p("Backtest walk-forward memutar waktu maju: setiap keputusan hanya boleh memakai informasi yang sudah ada "
          "saat itu. Data leakage terjadi bila informasi masa depan ikut masuk, sehingga hasil tampak jauh lebih "
          "baik daripada yang mungkin dicapai.")
    doc.bullets([
        f"Keputusan dibuat {CFG.odds.decision_lead_minutes} menit sebelum kickoff.",
        "Model dilatih hanya dengan laga yang sudah selesai pada saat itu (dipasang ulang sekali per hari).",
        "Hanya berita dengan waktu terbit tidak melewati waktu keputusan, dan odds keputusan yang sudah tercatat.",
        "Closing odds hanya untuk evaluasi, tidak pernah untuk memutuskan.",
        "Hasil laga baru mengubah bankroll setelah laga selesai.",
    ])
    doc.p(f"Demonstrasi pada {len(test)} laga EPL-SIM sejak 1 Januari 2026 "
          f"({len(training_window(finished, cutoff, CFG.model.history_days))} laga latih):", keep=True)
    doc.table(["Cara melatih model Poisson", "Brier pada laga uji"],
              [["Jujur: hanya data sebelum 1 Januari 2026", num(honest_b)],
               ["Bocor: laga uji ikut dipakai melatih", num(leaky_b)]], [9.0, 4.5])
    doc.p("Angka bocor lebih rendah (tampak lebih pintar) karena model sudah melihat jawabannya. Perbandingan jujur "
          "di atas memakai model yang dibekukan; engine backtest melatih ulang setiap hari. Mencoba banyak "
          "pengaturan lalu memilih yang terbaik pada periode uji juga bentuk kebocoran.")

    # 14
    def run(**kw):
        return run_backtest(data.matches, data.quotes, data.signals, CFG, **kw)

    main_run = run()
    runs = [("Poisson + berita", main_run), ("Poisson tanpa berita", run(use_news=False)),
            ("Elo (sepak bola)", run(soccer_model="elo")), ("Logistik (semua)", run(soccer_model="logistic", basketball_model="logistic"))]
    sums = [(n, summarize(r)) for n, r in runs]
    doc.h1("14. Hasil backtest data sintetis")
    doc.p("Data SINTETIS. Tabel ini contoh membaca laporan, bukan bukti edge di pasar nyata.", "Peringatan.", keep=True)
    doc.table(["Konfigurasi", "Taruhan", "ROI", "CLV wajar", "Max DD", "Brier"],
              [[n, s["n_bets"], pct(s["roi"]), pct(s["clv_fair_mean"]), pct(s["max_drawdown"], 1), num(s["brier_model"])]
               for n, s in sums], [5.2, 1.8, 2.2, 2.4, 2.0, 2.0],
              f"Laga dinilai: {sums[0][1]['n_matches']}. Brier closing line: {num(sums[0][1]['brier_closing'])}. "
              "Basket memakai Elo kecuali baris Logistik.")
    s = sums[0][1]
    doc.p(f"Konfigurasi default: ROI {pct(s['roi'])} (interval 95% {pct(s['roi_ci_low'], 1)} sampai "
          f"{pct(s['roi_ci_high'], 1)}), hit rate {pct(s['hit_rate'], 1)}, bankroll {rp(s['initial_bankroll'])} menjadi "
          f"{rp(s['final_bankroll'])}. CLV mentah {pct(s['clv_mean'])} tetapi CLV wajar {pct(s['clv_fair_mean'])}. "
          f"Vonis aplikasi: {s['verdict']['title']}.")
    doc.p("Pelajarannya: melewati ambang edge menurut model tidak berarti punya edge. Bila Brier model lebih tinggi "
          "daripada closing line, sebagian besar 'edge' yang terlihat kemungkinan adalah kesalahan model.")
    plot_bankroll(main_run, work / "bankroll.png")
    plot_calibration(main_run, work / "calibration.png")
    for file, width, caption in (("bankroll.png", 15.5, "Gambar 1. Bankroll virtual, konfigurasi default (data sintetis)."),
                                 ("calibration.png", 10.0, "Gambar 2. Kalibrasi model dan closing line (data sintetis).")):
        par = d.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.keep_with_next = True
        par.paragraph_format.line_spacing = 1.0
        par.add_run().add_picture(str(work / file), width=Cm(width))
        cap = d.add_paragraph(style="Caption")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.add_run(caption)

    # 15 (angka dari docs/validasi-data-asli.md: backtest dan scripts/analyze_historical_odds.py)
    doc.h1("15. Hasil uji pada data nyata")
    doc.p("Backtest walk-forward pada odds closing sungguhan, 1 unit per pilihan (ROI datar): EPL 2005-2015 "
          "(3.516 laga, sumber Beat The Bookie, CC BY-SA 4.0) dan NBA 2011-2022 (13.819 laga). Brier lebih kecil "
          "berarti lebih akurat.", keep=True)
    doc.table(["Data dan model", "ROI datar", "Brier model", "Brier closing"],
              [["EPL, Poisson (bawaan)", "-16.0%", "0.575", "0.563"],
               ["EPL, Elo", "-19.1%", "0.581", "0.563"],
               ["EPL, logistik", "-17.1%", "0.585", "0.563"],
               ["NBA, Elo (bawaan)", "-3.7%", "0.431", "0.409"],
               ["NBA, logistik", "-3.6%", "0.428", "0.409"]],
              [6.0, 2.4, 2.8, 2.8],
              note="Tanpa batas edge 20%. Keterbatasan: hanya odds closing, data berakhir 2022, Super League Indonesia "
                   "tidak diuji.")
    doc.p("Artinya tidak ada bukti edge. Pada laga yang dipilih model, peluang menurut model jauh di atas peluang "
          "pasar, padahal yang terjadi mendekati pasar (NBA Elo: model 52%, pasar 41%, nyata 41%). Selisih yang "
          "tampak seperti edge ternyata kesalahan model, dan menaikkan ambang edge tidak memunculkan profit. "
          "Laporan lengkap: docs/validasi-data-asli.md.", "Kesimpulan.")

    # 16
    doc.h1("16. Batasan dan latihan")
    doc.bullets([
        "Model rugi pada uji data nyata (bagian 15); paper trading ke depan dipakai untuk belajar, bukan mencari uang.",
        "Bobot berita, ambang, dan parameter model adalah pilihan rancangan, belum dioptimalkan pada data nyata.",
        "Model tidak mengenal susunan pemain, jadwal padat (kecuali hari istirahat di model logistik), atau cuaca.",
    ])
    doc.p("Coba jalankan dan bandingkan hasilnya:", keep=True)
    doc.code("python -m edge_sim backtest\npython -m edge_sim backtest --no-news\n"
             "python -m edge_sim backtest --soccer-model elo --leagues EPL-SIM")
    doc.bullets([
        "Hitung tangan satu contoh de-margin, lalu cocokkan dengan odds/margin.py.",
        "Ubah risk.min_edge menjadi 0.08 di config.yaml; amati jumlah taruhan dan lebar interval ROI.",
        "Jelaskan mengapa memilih pengaturan terbaik dari data uji membuat evaluasi tidak jujur.",
    ], "List Bullet")

    doc.h1("Rujukan")
    doc.p("Metadata DOI diperiksa lewat Crossref pada 1 Januari 2027; teks lengkap sebagian makalah berbayar dan "
          "tidak diperiksa. Rujukan [3] adalah buku dan dicantumkan tanpa tautan "
          "karena tidak diverifikasi daring.")
    refs = [
        ("Shin, H. S. (1993). Measuring the incidence of insider trading in a market for state-contingent claims. The Economic Journal, 103(420).", "10.2307/2234240"),
        ("Štrumbelj, E. (2014). On determining probability forecasts from betting odds. International Journal of Forecasting, 30(4).", "10.1016/j.ijforecast.2014.02.008"),
        ("Elo, A. E. (1978). The Rating of Chessplayers, Past and Present. Arco.", None),
        ("Hvattum, L. M., & Arntzen, H. (2010). Using ELO ratings for match result prediction in association football. International Journal of Forecasting, 26(3).", "10.1016/j.ijforecast.2009.10.002"),
        ("Maher, M. J. (1982). Modelling association football scores. Statistica Neerlandica, 36(3).", "10.1111/j.1467-9574.1982.tb00782.x"),
        ("Dixon, M. J., & Coles, S. G. (1997). Modelling association football scores and inefficiencies in the football betting market. Journal of the Royal Statistical Society C, 46(2).", "10.1111/1467-9876.00065"),
        ("Kelly, J. L. (1956). A new interpretation of information rate. Bell System Technical Journal, 35(4).", "10.1002/j.1538-7305.1956.tb03809.x"),
        ("MacLean, L. C., Thorp, E. O., & Ziemba, W. T. (2010). Long-term capital growth: the good and bad properties of the Kelly and fractional Kelly capital growth criteria. Quantitative Finance, 10(7).", "10.1080/14697688.2010.506108"),
        ("Brier, G. W. (1950). Verification of forecasts expressed in terms of probability. Monthly Weather Review, 78(1).", "10.1175/1520-0493(1950)078<0001:VOFEIT>2.0.CO;2"),
    ]
    for i, (text, doi) in enumerate(refs, 1):
        par = d.add_paragraph()
        par.paragraph_format.left_indent = Cm(0.8)
        par.paragraph_format.first_line_indent = Cm(-0.8)
        par.add_run(f"[{i}]\t{text} ")
        if doi:
            url = "https://doi.org/" + doi.replace("<", "%3C").replace(">", "%3E").replace(";", "%3B")
            doc.link(par, url)
    out.parent.mkdir(parents=True, exist_ok=True)
    d.core_properties.title = "Panduan Belajar Algoritma - Sports Odds Edge Simulator"
    d.core_properties.author = "Sports Odds Edge Simulator"
    d.save(out)


def finalize(path: Path, pdf: Path | None) -> None:
    """Isi daftar isi lewat Microsoft Word (hanya Windows)."""
    import win32com.client

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(path))
        doc.TablesOfContents(1).Update()
        doc.Save()
        if pdf:
            doc.ExportAsFixedFormat(str(pdf), 17)
        doc.Close(False)
    finally:
        word.Quit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finalize", action="store_true")
    parser.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    out = ROOT / "docs" / "Panduan-Algoritma.docx"
    with tempfile.TemporaryDirectory() as tmp:
        build(out, Path(tmp))
    if args.finalize:
        finalize(out, args.pdf.resolve() if args.pdf else None)
    print(out)


if __name__ == "__main__":
    main()
