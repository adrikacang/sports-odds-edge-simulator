"""Konfigurasi dari config.yaml (angka) dan .env (rahasia), divalidasi Pydantic."""

from __future__ import annotations

import os
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schemas import Sport


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppCfg(_Strict):
    mode: Literal["simulation"] = "simulation"
    timezone: str = "Asia/Jakarta"
    daily_run: str = Field("09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # sama dengan jadwal di n8n
    initial_bankroll: float = Field(1_000_000, gt=0)
    currency: str = "IDR"
    data_dir: str = "data"
    log_level: str = "INFO"


class LeagueCfg(_Strict):
    name: str
    sport: Sport
    odds_api_key: str | None = None
    thesportsdb_id: int | None = None
    openfootball: str | None = None
    openfootball_timezone: str = "Europe/London"  # jam di openfootball adalah waktu setempat
    openfootball_cup: list[str] = Field(default_factory=list)  # berkas di openfootball/champions-league, mis. [cl, clq]
    balldontlie: bool = False
    fpl: bool = False
    cup: bool = False                 # ada babak gugur: pasangan bisa bertemu lagi, dan 1X2 dinilai dari skor 90 menit
    country: str | None = None        # negara klub liga domestik ini, untuk model antarliga
    strength_leagues: list[str] = Field(default_factory=list)  # liga lain untuk mengukur kekuatan klub (model antarliga)
    history_seasons: list[int] = Field(default_factory=lambda: [2025, 2026])
    rss: list[str] = Field(default_factory=list)
    news_query: str = "injury team news"  # kata kunci pencarian berita Perplexity, ditambahkan setelah nama tim


class ApifyFieldsCfg(_Strict):
    """Nama kolom hasil actor (boleh bertitik, mis. `odds.home`)."""

    home_team: str = "home_team"
    away_team: str = "away_team"
    kickoff: str = "commence_time"
    home_odds: str = "home_odds"
    draw_odds: str = "draw_odds"
    away_odds: str = "away_odds"


class ApifyActorCfg(_Strict):
    actor: str
    input: dict = Field(default_factory=dict)
    odds_format: Literal["decimal", "american"] = "decimal"  # american: +145 / -175
    fields: ApifyFieldsCfg = Field(default_factory=ApifyFieldsCfg)


class OddsCfg(_Strict):
    margin_method: Literal["shin", "proportional"] = "shin"
    regions: str = "eu"
    price_rule: Literal["median", "best"] = "median"
    decision_lead_minutes: int = Field(60, ge=0)
    cache_minutes: int = Field(10, ge=0)
    max_age_hours: float = Field(24, gt=0)  # odds lebih tua dari ini tidak dipakai memasang
    closing_window_minutes: int = Field(90, ge=5)
    apify: dict[str, ApifyActorCfg] = Field(default_factory=dict)  # kunci = kode liga


class EloCfg(_Strict):
    k: float = Field(20, gt=0)
    home_advantage: float = 60
    season_regression: float = Field(0.2, ge=0, le=1)
    offseason_days: int = Field(60, gt=0)
    use_margin: bool = False


class PoissonCfg(_Strict):
    half_life_days: float = Field(240, gt=0)
    prior_matches: float = Field(4, ge=0)
    max_goals: int = Field(10, ge=5, le=20)
    dixon_coles: bool = True


class CrossLeagueCfg(_Strict):
    """Model kompetisi Eropa: kekuatan negara + selisih klub terhadap negaranya."""

    half_life_days: float = Field(400, gt=0)
    team_sd: float = Field(0.25, gt=0)       # sebaran klub di dalam satu negara (skala log gol)
    country_sd: float = Field(0.6, gt=0)     # sebaran antarnegara
    european_weight: float = Field(1.0, gt=0)
    max_goals: int = Field(10, ge=5, le=20)
    dixon_coles: bool = True


class LogisticCfg(_Strict):
    l2: float = Field(1.0, ge=0)
    iterations: int = Field(300, gt=0)


class ConfidenceCfg(_Strict):
    soccer: int = Field(20, gt=0)
    basketball: int = Field(30, gt=0)


class ModelCfg(_Strict):
    soccer: Literal["poisson", "elo", "logistic"] = "poisson"
    basketball: Literal["elo", "logistic"] = "elo"
    min_train_matches: int = Field(60, ge=1)
    history_days: int = Field(900, ge=30)
    full_confidence_matches: ConfidenceCfg = Field(default_factory=ConfidenceCfg)
    elo_soccer: EloCfg = Field(default_factory=EloCfg)
    elo_basketball: EloCfg = Field(
        default_factory=lambda: EloCfg(
            k=16, home_advantage=80, season_regression=0.25, offseason_days=90, use_margin=True
        )
    )
    poisson: PoissonCfg = Field(default_factory=PoissonCfg)
    cross_league: CrossLeagueCfg = Field(default_factory=CrossLeagueCfg)
    logistic: LogisticCfg = Field(default_factory=LogisticCfg)


class NewsAdjustCfg(_Strict):
    points_per_impact: float = Field(0.015, ge=0)
    max_shift: float = Field(0.03, ge=0, le=0.03)


class RiskCfg(_Strict):
    # Batas pengguna dipasang sebagai batas keras: hanya bisa diperketat lewat config.
    min_edge: float = Field(0.04, ge=0.04, lt=1)
    max_edge: float | None = Field(None, gt=0)  # di atas ini biasanya model yang keliru, bukan pasar
    min_confidence: float = Field(0.6, ge=0.6, le=1)
    kelly_fraction: float = Field(0.25, gt=0, le=0.25)
    max_stake_pct: float = Field(0.10, gt=0, le=0.10)
    max_daily_exposure_pct: float = Field(0.20, gt=0, le=0.20)
    daily_stop_loss_pct: float = Field(0.05, gt=0, le=0.05)
    min_stake: float = Field(5_000, ge=0)
    stake_rounding: float = Field(100, gt=0)
    max_odds: float | None = Field(None, gt=1)

    @model_validator(mode="after")
    def _edge_range(self):
        if self.max_edge is not None and self.max_edge <= self.min_edge:
            raise ValueError("risk.max_edge harus lebih besar dari risk.min_edge")
        return self

    def edge_ok(self, edge: float) -> bool:
        return edge >= self.min_edge - 1e-12 and (self.max_edge is None or edge <= self.max_edge + 1e-12)


class DurationCfg(_Strict):
    soccer: float = Field(2.25, gt=0)
    basketball: float = Field(2.75, gt=0)


class BacktestCfg(_Strict):
    match_duration_hours: DurationCfg = Field(default_factory=DurationCfg)

    def duration(self, sport: Sport) -> timedelta:
        hours = getattr(self.match_duration_hours, sport.value)
        return timedelta(hours=hours)


class NewsCfg(_Strict):
    enabled: bool = True
    provider: Literal["ollama", "perplexity", "openai", "none"] = "ollama"
    model: str = "qwen2.5:7b"
    timeout_seconds: float = Field(120, gt=0)
    max_retries: int = Field(2, ge=0, le=2)
    max_articles_per_team: int = Field(5, ge=1)
    max_chars_per_team: int = Field(1200, ge=100)
    max_output_tokens: int = Field(220, ge=50)
    daily_token_budget: int = Field(30_000, ge=0)
    max_searches_per_day: int = Field(60, ge=0)  # provider perplexity: cari berita per tim ($0,001); 0 = RSS saja
    cache_hours: float = Field(6, ge=0)
    fetch_articles: bool = False        # True: baca halaman artikel (patuh robots.txt), lebih boros token
    llm_when_structured: bool = False   # False: jika data cedera terstruktur ada, LLM tidak dipanggil
    user_agent: str = "edge-sim-research/0.1"


class SentimentCfg(_Strict):
    """Validasi terakhir: berita dinilai hanya untuk laga yang sudah lolos semua saringan lain."""

    enabled: bool = True
    model: str = "pplx-decider-v1.3"
    max_gap: float = Field(1.0, gt=0, le=4)
    max_checks_per_day: int = Field(30, ge=0)


class Settings(_Strict):
    app: AppCfg = Field(default_factory=AppCfg)
    leagues: dict[str, LeagueCfg] = Field(default_factory=dict)
    support_leagues: dict[str, LeagueCfg] = Field(default_factory=dict)  # hanya data hasil: tanpa odds dan taruhan
    odds: OddsCfg = Field(default_factory=OddsCfg)
    model: ModelCfg = Field(default_factory=ModelCfg)
    news_adjustment: NewsAdjustCfg = Field(default_factory=NewsAdjustCfg)
    risk: RiskCfg = Field(default_factory=RiskCfg)
    backtest: BacktestCfg = Field(default_factory=BacktestCfg)
    news: NewsCfg = Field(default_factory=NewsCfg)
    sentiment: SentimentCfg = Field(default_factory=SentimentCfg)
    root: Path = Field(default_factory=Path.cwd)

    @model_validator(mode="after")
    def _known_strength_leagues(self):
        known = {**self.support_leagues, **self.leagues}
        for key, cfg in known.items():
            missing = [name for name in cfg.strength_leagues if name not in known]
            if missing:
                raise ValueError(f"strength_leagues {key} tidak dikenal: {', '.join(missing)}")
        return self

    def league_cfg(self, key: str) -> LeagueCfg:
        """Setelan liga, termasuk liga pendukung yang hasilnya hanya dipakai model."""
        return self.leagues[key] if key in self.leagues else self.support_leagues[key]

    def data_path(self, *parts: str) -> Path:
        base = Path(self.app.data_dir)
        if not base.is_absolute():
            base = self.root / base
        return base.joinpath(*parts)

    def database_url(self) -> str:
        url = os.getenv("DATABASE_URL", "").strip()
        if url:
            return url
        path = self.data_path("edge_sim.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path.as_posix()}"

    @staticmethod
    def secret(name: str) -> str | None:
        value = os.getenv(name, "").strip()
        return value or None


def find_root() -> Path:
    explicit = os.getenv("EDGE_SIM_HOME", "").strip()
    if explicit:
        return Path(explicit).resolve()
    here = Path.cwd().resolve()
    for folder in (here, *here.parents):
        if (folder / "config.yaml").is_file():
            return folder
    return Path(__file__).resolve().parents[3]


def load_settings(path: str | os.PathLike[str] | None = None) -> Settings:
    if path is None:
        path = os.getenv("EDGE_SIM_CONFIG", "").strip() or None
    root = find_root() if path is None else Path(path).resolve().parent
    load_dotenv(root / ".env", override=False)
    file = Path(path) if path else root / "config.yaml"
    raw = yaml.safe_load(file.read_text(encoding="utf-8")) if file.is_file() else {}
    raw = raw or {}
    news = dict(raw.get("news") or {})
    if os.getenv("LLM_PROVIDER", "").strip():
        news["provider"] = os.environ["LLM_PROVIDER"].strip().lower()
    if os.getenv("LLM_MODEL", "").strip():
        news["model"] = os.environ["LLM_MODEL"].strip()
    if news:
        raw["news"] = news
    return Settings(**raw, root=root)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
