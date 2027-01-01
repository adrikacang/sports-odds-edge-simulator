"""Daftar taruhan VIRTUAL dalam Excel (.xlsx), plus lembar untuk mengisi odds manual.

Lembar: "Pilihan" (tim dan jumlah), "Juara UCL" (peluang juara), "Isi Odds" (diisi pengguna, lalu dibaca kembali),
"Dilewati".
"""

from __future__ import annotations

import textwrap
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

PICKS_SHEET, ODDS_SHEET, SKIPPED_SHEET = "Pilihan", "Isi Odds", "Dilewati"
PROPOSED = "usulan"  # status pilihan yang belum masuk ledger
# ROI taruhan datar: tidak berubah saat aturan modal diganti (docs/validasi-data-asli.md).
DISCLAIMER = ("SIMULASI modal virtual. Pada uji data nyata model bawaan RUGI di semua kompetisi yang diuji (ROI taruhan "
              "datar, sebelum batas edge 20% dipasang: EPL -16,0%, Championship -7,3%, La Liga -15,3%, NBA -3,7%, Liga Champions -13,6%) dan kalah akurat "
              "dari odds pasar. Jangan dipakai bertaruh uang asli.")
RUPIAH = '"Rp"#,##0;[Red]-"Rp"#,##0;"Rp"0'

_HEAD_FILL = PatternFill("solid", fgColor="1F5F66")
_INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
_LINE = Side(style="thin", color="D9D9D9")
_BORDER = Border(left=_LINE, right=_LINE, top=_LINE, bottom=_LINE)


def _local(value: datetime, tz: ZoneInfo) -> datetime:
    """Excel tidak mengenal zona waktu: simpan waktu setempat."""
    return value.astimezone(tz).replace(tzinfo=None)


def _title(sheet: Worksheet, title: str, lines: list[str]) -> int:
    sheet["A1"] = title
    sheet["A1"].font = Font(name="Calibri", size=16, bold=True)
    for offset, line in enumerate(lines, start=2):
        sheet.cell(offset, 1, line).font = Font(name="Calibri", size=10, italic=False, color="595959")
    return len(lines) + 3  # baris header tabel


def _set_height(sheet: Worksheet, row: int, texts: dict[int, object]) -> None:
    """Tinggi baris eksplisit: tinggi otomatis Excel memotong baris terakhir saat halaman diperkecil."""
    lines = 1
    for index, text in texts.items():
        width = int(sheet.column_dimensions[get_column_letter(index)].width)
        lines = max(lines, len(textwrap.wrap(str(text or ""), width)))
    sheet.row_dimensions[row].height = 15 * lines + 3


def _header(sheet: Worksheet, row: int, columns: list[tuple[str, float]]) -> None:
    for index, (label, width) in enumerate(columns, start=1):
        cell = sheet.cell(row, index, label)
        cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
        cell.fill = _HEAD_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
        sheet.column_dimensions[cell.column_letter].width = width
    _set_height(sheet, row, {index: label for index, (label, _) in enumerate(columns, start=1)})
    sheet.freeze_panes = sheet.cell(row + 1, 1)
    sheet.print_title_rows = f"{row}:{row}"  # terulang di setiap halaman cetak


def _write_row(sheet: Worksheet, row: int, values: list, formats: dict[int, str], wrap: set[int],
               formulas: set[int] = frozenset()) -> None:
    for index, value in enumerate(values, start=1):
        if isinstance(value, str):
            value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell = sheet.cell(row, index, value)
        cell.font = Font(name="Calibri")
        cell.border = _BORDER
        cell.alignment = Alignment(vertical="top", wrap_text=index in wrap)
        if index in formats:
            cell.number_format = formats[index]
        # Teks dari sumber luar (nama tim, alasan) tidak boleh dibaca sebagai rumus.
        if isinstance(value, str) and value.startswith("=") and index not in formulas:
            cell.data_type = "s"
    _set_height(sheet, row, {index: values[index - 1] for index in wrap})


def selection_label(selection: str, home: str, away: str) -> str:
    return home if selection == "home" else away if selection == "away" else "Seri (draw)"


def _picks_sheet(sheet: Worksheet, picks: list[dict], info: dict, tz: ZoneInfo) -> None:
    header = _title(sheet, "Daftar taruhan virtual (simulasi)", [
        DISCLAIMER,
        *([info["note"]] if info.get("note") else []),
        f"Dibuat {_local(info['generated_at'], tz):%d-%m-%Y %H:%M} WIB · bankroll virtual "
        f"Rp{info['bankroll']:,.0f}".replace(",", "."),
        *([info["limits"]] if info.get("limits") else []),
        *(["Status usulan: belum dicatat sebagai taruhan virtual. Jumlahnya dihitung ulang saat dicatat."]
          if any(pick["status"] == PROPOSED for pick in picks) else []),
    ])
    sheet["A2"].font = Font(name="Calibri", size=11, bold=True, color="9C0006")  # hasil uji data nyata
    columns = [("No", 5), ("Kickoff (WIB)", 17), ("Liga", 16), ("Tim yang dipilih", 28),
               ("Jumlah virtual (Rp)", 16), ("Pertandingan", 40), ("Odds", 7), ("Untung bila menang", 16),
               ("Peluang model", 10), ("Edge", 8), ("Status", 15), ("Alasan", 70)]
    _header(sheet, header, columns)
    first = header + 1
    formats = {2: "dd-mm-yyyy hh:mm", 5: RUPIAH, 7: "0.00", 8: RUPIAH, 9: "0.0%", 10: "0.0%"}
    for number, pick in enumerate(sorted(picks, key=lambda p: p["kickoff"]), start=1):
        row = header + number
        _write_row(sheet, row, [
            number, _local(pick["kickoff"], tz), pick["league"],
            selection_label(pick["selection"], pick["home"], pick["away"]), pick["stake"],
            f"{pick['home']} vs {pick['away']}", pick["odds"], f"=E{row}*(G{row}-1)",
            pick["p_model"], pick["edge"], pick["status"], pick["alasan"],
        ], formats, wrap={4, 6, 12}, formulas={8})
        sheet.cell(row, 4).font = Font(name="Calibri", bold=True)
        sheet.cell(row, 5).font = Font(name="Calibri", bold=True)
    if picks:
        last = header + len(picks)
        every, proposed = "SUM({0})", f'SUMIF(K{first}:K{last},"{PROPOSED}",{{0}})'
        totals = [("TOTAL", every)]
        if len({pick["status"] == PROPOSED for pick in picks}) == 2:  # jangan campur yang dicatat dan usulan
            totals = [("Sudah dicatat", f"{every}-{proposed}"), ("Usulan", proposed), ("TOTAL", every)]
        for row, (label, formula) in enumerate(totals, start=last + 1):
            sheet.cell(row, 4, label).font = Font(name="Calibri", bold=True)
            for column in ("E", "H"):
                cell = sheet[f"{column}{row}"]
                cell.value = "=" + formula.format(f"{column}{first}:{column}{last}")
                cell.number_format = RUPIAH
                cell.font = Font(name="Calibri", bold=True)
    else:
        sheet.cell(first, 1, f"Tidak ada pilihan yang lolos aturan saat ini. Lihat lembar '{SKIPPED_SHEET}' "
                             f"untuk alasannya, atau isi odds di lembar '{ODDS_SHEET}'.")
    _fit_page(sheet)


def _champion_sheet(sheet: Worksheet, data: dict, tz: ZoneInfo) -> None:
    """Peluang juara per klub. Kolom kuning boleh diisi odds juara dari bandar; edge dihitung rumus Excel."""
    made = _local(datetime.fromisoformat(data["generated_at"]), tz)
    header = _title(sheet, f"Prediksi juara {data['name']} {data['season']} (simulasi)", [
        f"{data['stage_label']}. " + f"{data['simulations']:,}".replace(",", ".")
        + f" skenario, dihitung {made:%d-%m-%Y %H:%M} WIB.",
        "Odds wajar = 1 / peluang juara. Odds bandar baru menarik bila jelas lebih tinggi dari angka ini.",
        "Kolom kuning opsional: isi odds juara dari bandar untuk melihat edge-nya. Bukan saran taruhan.",
    ])
    _header(sheet, header, [("Klub", 26), ("Peringkat fase liga", 11), ("Poin", 7), ("Peluang juara", 10),
                            ("Odds wajar", 10), ("Odds bandar (isi sendiri)", 13), ("Edge", 9), ("Final", 9),
                            ("Semifinal", 10), ("Perempat final", 10), ("16 besar", 9), ("8 besar fase liga", 10)])
    formats = {4: "0.0%", 5: "#,##0.00", 6: "0.00", 7: "0.0%", **{column: "0.0%" for column in range(8, 13)}}
    for row, team in enumerate(data["teams"], start=header + 1):
        _write_row(sheet, row, [
            team["team"], team["rank"], team["points"], team["p_title"], team["fair_odds"], None,
            f'=IF(ISNUMBER(F{row}),D{row}*F{row}-1,"")', team["p_final"], team["p_sf"], team["p_qf"], team["p_r16"],
            team["p_top8"],
        ], formats, wrap={1}, formulas={7})
        sheet.cell(row, 1).font = Font(name="Calibri", bold=True)
        sheet.cell(row, 6).fill = _INPUT_FILL
    _fit_page(sheet)


def _fit_page(sheet: Worksheet) -> None:
    """Saat dicetak: lanskap, semua kolom dalam satu halaman."""
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _odds_sheet(sheet: Worksheet, matches: list[dict], tz: ZoneInfo) -> None:
    header = _title(sheet, "Isi odds manual", [
        "Isi kolom kuning dengan odds desimal (mis. 1.85), simpan, lalu seret berkas ini ke buat_excel.bat.",
        'Linux atau terminal: python -m edge_sim picks --odds-file "lokasi-berkas-ini.xlsx"',
    ])
    _header(sheet, header, [("ID laga (jangan diubah)", 44), ("Kickoff (WIB)", 17), ("Liga", 16),
                            ("Tuan rumah", 26), ("Tamu", 26), ("Odds tuan rumah", 12), ("Odds seri", 11),
                            ("Odds tamu", 11)])
    for offset, match in enumerate(sorted(matches, key=lambda m: m["kickoff"]), start=1):
        row = header + offset
        _write_row(sheet, row, [match["match_id"], _local(match["kickoff"], tz), match["league"],
                                match["home"], match["away"], None, None, None],
                   {2: "dd-mm-yyyy hh:mm", 6: "0.00", 7: "0.00", 8: "0.00"}, wrap={1, 4, 5})
        inputs = [6, 8] if match["sport"] == "basketball" else [6, 7, 8]
        for column in inputs:
            sheet.cell(row, column).fill = _INPUT_FILL
        if match["sport"] == "basketball":
            sheet.cell(row, 7, "-").alignment = Alignment(horizontal="center")
    _fit_page(sheet)


def _skipped_sheet(sheet: Worksheet, skipped: list[dict], tz: ZoneInfo) -> None:
    header = _title(sheet, "Laga yang dilewati", ["Alasan setiap laga tidak masuk daftar."])
    _header(sheet, header, [("Kickoff (WIB)", 17), ("Liga", 16), ("Pertandingan", 44), ("Alasan", 80)])
    for offset, item in enumerate(sorted(skipped, key=lambda m: m["kickoff"]), start=1):
        _write_row(sheet, header + offset, [_local(item["kickoff"], tz), item["league"],
                                            f"{item['home']} vs {item['away']}", item["reason"]],
                   {1: "dd-mm-yyyy hh:mm"}, wrap={3, 4})
    _fit_page(sheet)


def write_picks_workbook(
    path: Path | str, picks: list[dict], odds_needed: list[dict], skipped: list[dict], info: dict,
    timezone_name: str = "Asia/Jakarta", champions: list[dict] | None = None,
) -> None:
    tz = ZoneInfo(timezone_name)
    book = Workbook()
    sheet = book.active
    sheet.title = PICKS_SHEET
    _picks_sheet(sheet, picks, info, tz)
    for data in champions or []:
        _champion_sheet(book.create_sheet(f"Juara {data['league']}"), data, tz)
    _odds_sheet(book.create_sheet(ODDS_SHEET), odds_needed, tz)
    _skipped_sheet(book.create_sheet(SKIPPED_SHEET), skipped, tz)
    if isinstance(path, (str, Path)):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def read_odds_sheet(path: Path | str) -> list[dict]:
    """Baris lembar "Isi Odds" yang odds-nya sudah diisi."""
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if ODDS_SHEET not in book.sheetnames:
            raise ValueError(f"lembar '{ODDS_SHEET}' tidak ada di {path}")
        rows, started = [], False
        for values in book[ODDS_SHEET].iter_rows(values_only=True):
            if not started:
                started = bool(values and values[0] == "ID laga (jangan diubah)")
                continue
            match_id, home, draw, away = values[0], values[5], values[6], values[7]
            if not match_id or (home in (None, "") and away in (None, "")):
                continue
            rows.append({"match_id": str(match_id), "home": home, "draw": None if draw in ("", "-") else draw,
                         "away": away})
        return rows
    finally:
        book.close()
