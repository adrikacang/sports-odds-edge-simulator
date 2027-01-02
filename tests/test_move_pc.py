"""Pindah PC (scripts/move_pc.py) tanpa Docker: yang tidak ada di GitHub harus sampai utuh ke PC baru."""

from __future__ import annotations

from zipfile import ZipFile

import pytest

import move_pc

DUMP = b"-- ledger\nCOPY decisions FROM stdin;\n1\tArsenal\n\\.\n"


@pytest.fixture
def pcs(tmp_path, monkeypatch):
    """Dua folder proyek. `use(nama)` berpindah PC; `restored` berisi data yang masuk ke database PC baru."""
    files = {
        "lama/.env": "ODDS_API_KEY=kunci-uji\nAPIFY_TOKEN=\nPOSTGRES_PASSWORD=sandi-lama\n",
        "lama/config.yaml": "modal: 1", "lama/CATATAN-SESI.md": "catatan",
        "lama/data/history/EPL.csv": "laga", "lama/data/edge_sim.db": "sqlite",
        # yang tidak ikut
        "lama/data/edge_sim.db.lock": "", "lama/data/picks/~$daftar.xlsx": "", "lama/data/sample/matches.csv": "x",
        "lama/data/datasets/_raw/besar.zip": "x", "lama/README.md": "x",
        "baru/config.yaml": "modal: 2",
        "baru/.env.example": "# contoh\nODDS_API_KEY=\nAPIFY_TOKEN=\nPOSTGRES_PASSWORD=\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    restored = []

    def database(*command, data=b""):
        if command[0] == "pg_dump":
            return DUMP
        restored.append(data)

    monkeypatch.setattr(move_pc.shutil, "which", lambda name: "docker")
    monkeypatch.setattr(move_pc, "ensure_docker", lambda: None)
    monkeypatch.setattr(move_pc, "database", database)
    monkeypatch.setattr("builtins.input", lambda question: pytest.fail("PC kosong tidak perlu ditanya"))

    def use(name):
        monkeypatch.setattr(move_pc, "ROOT", tmp_path / name)
        monkeypatch.setattr(move_pc, "has_docker_ledger", lambda: name == "lama")
        return tmp_path / name

    use.restored = restored
    return use


def test_everything_github_lacks_arrives(pcs):
    pcs("lama")
    bundle = move_pc.pack()
    assert set(ZipFile(bundle).namelist()) == {
        *move_pc.SETTINGS, "data/history/EPL.csv", "data/edge_sim.db", move_pc.LEDGER}
    new = pcs("baru")
    move_pc.unpack(bundle)
    assert (new / ".env").read_text(encoding="utf-8") == (
        "# contoh\nODDS_API_KEY=kunci-uji\nAPIFY_TOKEN=\nPOSTGRES_PASSWORD=sandi-lama\n")
    assert (new / "data" / "history" / "EPL.csv").read_text(encoding="utf-8") == "laga"
    assert (new / "config.yaml").read_text(encoding="utf-8") == "modal: 1"
    assert (new / "CATATAN-SESI.md").is_file() and pcs.restored == [DUMP]


def test_same_settings_keep_the_line_endings_git_expects(pcs):
    (pcs("lama") / "config.yaml").write_bytes(b"modal: 1\nbatas: 2\n")
    bundle = move_pc.pack()
    config = pcs("baru") / "config.yaml"
    config.write_bytes(b"modal: 1\r\nbatas: 2\r\n")
    move_pc.unpack(bundle)
    assert config.read_bytes() == b"modal: 1\r\nbatas: 2\r\n"


def test_password_of_an_existing_database_is_kept(pcs):
    """Postgres hanya membaca kata sandi saat pertama dibuat, jadi menggantinya akan mengunci aplikasi."""
    pcs("lama")
    bundle = move_pc.pack()
    new = pcs("baru")
    (new / ".env").write_text("ODDS_API_KEY=\nPOSTGRES_PASSWORD=sandi-baru\n", encoding="utf-8")
    move_pc.unpack(bundle)
    assert (new / ".env").read_text(encoding="utf-8") == "ODDS_API_KEY=kunci-uji\nPOSTGRES_PASSWORD=sandi-baru\n"


@pytest.mark.parametrize("answer", ["", "t"])
def test_existing_bets_are_only_replaced_with_permission(pcs, monkeypatch, answer):
    root = pcs("lama")
    bundle = move_pc.pack()
    (root / "data" / "edge_sim.db").write_text("lebih baru", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda question: answer)
    with pytest.raises(SystemExit, match="Tidak ada yang diubah"):
        move_pc.unpack(bundle)
    assert (root / "data" / "edge_sim.db").read_text(encoding="utf-8") == "lebih baru" and not pcs.restored


def test_other_zip_files_are_refused(pcs, tmp_path):
    pcs("baru")
    with ZipFile(tmp_path / "lain.zip", "w") as other:
        other.writestr("foto.jpg", "x")
    with pytest.raises(SystemExit, match="bukan berkas pindahan"):
        move_pc.unpack(tmp_path / "lain.zip")
