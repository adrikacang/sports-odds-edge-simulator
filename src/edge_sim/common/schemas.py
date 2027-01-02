"""Skema data bersama. Semua angka keputusan dihitung kode deterministik, bukan LLM."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Selection = Literal["home", "draw", "away"]
QuoteKind = Literal["decision", "closing"]


class Sport(str, Enum):
    SOCCER = "soccer"
    BASKETBALL = "basketball"

    @property
    def market(self) -> str:
        return "1X2" if self is Sport.SOCCER else "ML"

    @property
    def fixture_tolerance(self) -> timedelta:
        """Selisih waktu maksimum agar dua data dianggap laga yang sama (NBA main beruntun tiap 24 jam)."""
        return timedelta(hours=36 if self is Sport.SOCCER else 12)

    @property
    def selections(self) -> tuple[str, ...]:
        return ("home", "draw", "away") if self is Sport.SOCCER else ("home", "away")


def to_utc(value: datetime) -> datetime:
    """Datetime tanpa zona dianggap UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class Match(BaseModel):
    match_id: str
    league: str
    sport: Sport
    kickoff: datetime
    home_team: str
    away_team: str
    home_score: int | None = Field(None, ge=0)  # skor 90 menit, sama seperti pasar 1X2
    away_score: int | None = Field(None, ge=0)
    winner: Literal["home", "away"] | None = None  # yang lolos bila duel berlanjut ke perpanjangan waktu atau penalti
    neutral: bool = False  # tempat netral (final)

    @field_validator("kickoff")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    @property
    def finished(self) -> bool:
        return self.home_score is not None and self.away_score is not None

    @property
    def result(self) -> str | None:
        if not self.finished:
            return None
        if self.home_score > self.away_score:
            return "home"
        if self.home_score < self.away_score:
            return "away"
        return "draw"


class OddsQuote(BaseModel):
    """Odds desimal satu pertandingan pada satu waktu."""

    match_id: str
    bookmaker: str = "market"
    kind: QuoteKind = "decision"
    captured_at: datetime
    home: float = Field(gt=1.0, allow_inf_nan=False)
    draw: float | None = Field(None, gt=1.0, allow_inf_nan=False)
    away: float = Field(gt=1.0, allow_inf_nan=False)

    @field_validator("captured_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    def prices(self, sport: Sport) -> dict[str, float]:
        if sport is Sport.SOCCER:
            if self.draw is None:
                raise ValueError(f"odds seri wajib untuk sepak bola ({self.match_id})")
            return {"home": self.home, "draw": self.draw, "away": self.away}
        return {"home": self.home, "away": self.away}


class NewsSignal(BaseModel):
    """Keluaran News Agent. impact: -2 (sangat merugikan tim) sampai +2 (sangat menguntungkan)."""

    model_config = ConfigDict(extra="forbid")

    match_id: str
    team: str
    absent_players: list[str] = Field(default_factory=list)
    impact: float = Field(ge=-2, le=2)
    confidence: float = Field(ge=0, le=1)
    sources: list[str] = Field(default_factory=list)
    as_of: datetime | None = None
    origin: str | None = None  # "structured" (tanpa LLM) atau "llm"

    @field_validator("as_of")
    @classmethod
    def _utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else to_utc(value)


class Sentiment(BaseModel):
    """Sentimen berita sebelum laga: -2 (jauh lebih lemah dari biasanya) sampai +2 (jauh lebih kuat)."""

    match_id: str
    home: float = Field(ge=-2, le=2, allow_inf_nan=False)
    away: float = Field(ge=-2, le=2, allow_inf_nan=False)
    sources: list[str] = Field(default_factory=list)  # kosong: tidak ada berita, dianggap netral
    as_of: datetime

    @field_validator("as_of")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)


class Candidate(BaseModel):
    """Satu pilihan (home/draw/away) yang dinilai Decision API."""

    match_id: str
    league: str
    sport: Sport
    kickoff: datetime
    home_team: str
    away_team: str
    selection: Selection
    odds: float = Field(gt=1.0)
    p_model: float = Field(ge=0, le=1)  # sesudah penyesuaian berita
    p_model_base: float | None = Field(None, ge=0, le=1)
    p_market: float | None = Field(None, ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    news_shift: float = 0.0
    sentiment: Sentiment | None = None  # None: belum dicek
    model: str = ""

    @field_validator("kickoff")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    @property
    def market(self) -> str:
        return self.sport.market

    @property
    def edge(self) -> float:
        return self.p_model * self.odds - 1.0


class ManualPick(BaseModel):
    """Taruhan virtual pilihan pengguna: hasil dan jumlahnya tidak harus mengikuti saran model."""

    match_id: str
    selection: Selection
    stake: float = Field(gt=0, allow_inf_nan=False)


class Decision(BaseModel):
    match_id: str
    market: str
    selection: Selection | None = None
    odds: float | None = None
    p_model: float | None = None
    edge: float | None = None
    stake: float = 0.0
    alasan: str
    action: Literal["bet", "skip"] = "skip"
    reason_code: str = ""
    confidence: float | None = None
    p_market: float | None = None
    p_model_base: float | None = None
    news_shift: float = 0.0
    model: str = ""
    league: str = ""
    home_team: str = ""
    away_team: str = ""
    kickoff: datetime | None = None
