"""Tata letak Excel: alasan panjang tidak boleh terpotong dan teks batas mengikuti konfigurasi."""

import io
from datetime import datetime, timezone

from openpyxl import load_workbook

from edge_sim.export.excel import write_picks_workbook

NOW = datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc)


INFO = {"generated_at": NOW, "bankroll": 1_000_000, "limits": "Batas: maksimum 10% bankroll per taruhan."}


def _pick(reason: str, status: str = "dicatat") -> dict:
    return {"kickoff": NOW, "league": "EPL", "selection": "away", "home": "Sunderland", "away": "Hull City",
            "stake": 23_600, "odds": 4.09, "p_model": 0.363, "edge": 0.486, "status": status, "alasan": reason}


def _sheet(picks: list[dict]):
    buffer = io.BytesIO()
    write_picks_workbook(buffer, picks, [], [], INFO)
    sheet = load_workbook(buffer)["Pilihan"]
    return sheet, next(row for row in range(1, 12) if sheet.cell(row, 1).value == "No")


def test_row_height_follows_the_longest_wrapped_text():
    sheet, header = _sheet([_pick("edge 6.7%"), _pick("batas eksposur harian " * 8)])
    short, long = (sheet.row_dimensions[header + offset].height for offset in (1, 2))
    assert short == 18 and long == 48  # satu baris dan tiga baris teks
    assert sheet.row_dimensions[header].height == 33  # "Jumlah virtual (Rp)" butuh dua baris
    assert INFO["limits"] in [sheet.cell(row, 1).value for row in range(1, header)]


def test_totals_separate_recorded_bets_from_proposals():
    sheet, header = _sheet([_pick("a"), _pick("b", "usulan")])
    first, last = header + 1, header + 2
    cells = {sheet.cell(row, 4).value: sheet.cell(row, 5).value for row in range(last + 1, last + 4)}
    everything, proposals = f"SUM(E{first}:E{last})", f'SUMIF(K{first}:K{last},"usulan",E{first}:E{last})'
    assert cells == {"Sudah dicatat": f"={everything}-{proposals}", "Usulan": f"={proposals}", "TOTAL": f"={everything}"}

    sheet, header = _sheet([_pick("a")])
    assert [sheet.cell(header + offset, 4).value for offset in (2, 3)] == ["TOTAL", None]
