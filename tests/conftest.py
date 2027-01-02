"""Test tidak boleh memakai kunci API asli: load_settings ikut membaca .env di PC pengguna."""

import pytest

KEYS = ("ODDS_API_KEY", "APIFY_TOKEN", "BALLDONTLIE_API_KEY", "THESPORTSDB_KEY", "PERPLEXITY_API_KEY", "OPENAI_API_KEY")


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    for name in KEYS:
        monkeypatch.setenv(name, "")  # dikosongkan, bukan dihapus: load_dotenv tidak menimpa nilai yang sudah ada
