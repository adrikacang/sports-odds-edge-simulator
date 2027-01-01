import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "import_historical_odds.py"
_SPEC = importlib.util.spec_from_file_location("import_historical_odds", _PATH)
importer = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(importer)


def test_american_to_decimal():
    assert importer.american_to_decimal(150) == 2.5
    assert importer.american_to_decimal(-200) == 1.5
    assert importer.american_to_decimal(0) is None
    assert importer.american_to_decimal("NL") is None


@pytest.mark.parametrize("season,raw,expected", [
    (2019, 20190801, (2020, 8, 1)),    # bubble salah tahun
    (2019, 20191011, (2020, 10, 11)),  # Final 2020
    (2019, 20191022, (2019, 10, 22)),  # pembukaan musim asli
    (2019, 20200310, (2020, 3, 10)),
    (2018, 20181016, (2018, 10, 16)),
])
def test_fix_nba_date(season, raw, expected):
    assert importer.fix_nba_date(season, float(raw)) == datetime(*expected, tzinfo=timezone.utc)


def test_snapshot_median_and_minimum_books():
    row = {f"{side}_b{b}_70": "nan" for side in ("home", "draw", "away") for b in range(1, 33)}
    for book, value in ((1, "2.0"), (2, "2.2"), (3, "2.4")):
        for side in ("home", "draw", "away"):
            row[f"{side}_b{book}_70"] = value
    assert importer.snapshot(row, 70) == (2.2, 2.2, 2.2)
    row["draw_b3_70"] = "nan"
    assert importer.snapshot(row, 70) is None
    assert importer.snapshot(row, 71) is None


def test_generated_datasets_have_no_lookahead():
    """Jika dataset sudah dibuat: odds keputusan selalu sebelum kickoff dan bisa dimuat."""
    from edge_sim.data_sources.csv_dataset import load_dataset

    folder = importer.ROOT / "data" / "datasets" / "nba_2011_2022_closing"
    if not (folder / "matches.csv").is_file():
        pytest.skip("dataset belum diimpor")
    data = load_dataset(folder)
    kickoff = {m.match_id: m.kickoff for m in data.matches}
    for match_id, quotes in data.quotes.items():
        assert all(q.captured_at < kickoff[match_id] for q in quotes if q.kind == "decision")
    # Agustus 2019 tidak ada laga NBA; kalau ada, koreksi tanggal bubble gagal.
    assert not [m for m in data.matches if (m.kickoff.year, m.kickoff.month) in ((2019, 8), (2019, 9))]
