"""Ledger SQLite/Postgres: semua keputusan, odds saat itu, closing odds, hasil, P&L, bankroll."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Iterable, Iterator, Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import JSON, DateTime, Float, Index, Integer, String, Text, create_engine, func, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.types import TypeDecorator

from ..common.locks import file_lock
from ..common.schemas import Decision, Match, NewsSignal, OddsQuote, Sentiment, Sport, to_utc
from ..decision.risk import DayState
from ..odds.margin import fair_probabilities

SETTLED = ("won", "lost")


class UTCDateTime(TypeDecorator):
    """Disimpan sebagai UTC tanpa zona, dikembalikan dengan zona UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else to_utc(value).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    pass


class AccountRow(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), index=True)
    initial_bankroll: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    archived: Mapped[int] = mapped_column(Integer, default=0)


class MatchRow(Base):
    __tablename__ = "matches"
    match_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    league: Mapped[str] = mapped_column(String(20), index=True)
    sport: Mapped[str] = mapped_column(String(20))
    kickoff: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    home_team: Mapped[str] = mapped_column(String(80))
    away_team: Mapped[str] = mapped_column(String(80))
    home_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="")


class OddsRow(Base):
    __tablename__ = "odds"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(String(200), index=True)
    bookmaker: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(12))
    captured_at: Mapped[datetime] = mapped_column(UTCDateTime)
    home: Mapped[float] = mapped_column(Float)
    draw: Mapped[float | None] = mapped_column(Float, nullable=True)
    away: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(40), default="")


class NewsRow(Base):
    __tablename__ = "news_signals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(String(200), index=True)
    team: Mapped[str] = mapped_column(String(80))
    impact: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    absent_players: Mapped[list] = mapped_column(JSON, default=list)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    origin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    as_of: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SentimentRow(Base):
    __tablename__ = "sentiment_checks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[str] = mapped_column(String(200), index=True)
    home: Mapped[float] = mapped_column(Float)
    away: Mapped[float] = mapped_column(Float)
    sources: Mapped[list] = mapped_column(JSON, default=list)
    as_of: Mapped[datetime] = mapped_column(UTCDateTime)


class DecisionRow(Base):
    __tablename__ = "decisions"
    # Satu akun hanya boleh punya satu taruhan aktif per laga, juga bila ditulis dua proses sekaligus.
    __table_args__ = (
        Index(
            "uq_one_bet_per_match", "account_id", "match_id", unique=True,
            sqlite_where=text("action = 'bet' AND status != 'void'"),
            postgresql_where=text("action = 'bet' AND status != 'void'"),
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(Integer, index=True)
    match_id: Mapped[str] = mapped_column(String(200), index=True)
    league: Mapped[str] = mapped_column(String(20))
    sport: Mapped[str] = mapped_column(String(20))
    home_team: Mapped[str] = mapped_column(String(80))
    away_team: Mapped[str] = mapped_column(String(80))
    kickoff: Mapped[datetime] = mapped_column(UTCDateTime)
    market: Mapped[str] = mapped_column(String(8))
    selection: Mapped[str | None] = mapped_column(String(8), nullable=True)
    odds: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_model: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_model_base: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_market: Mapped[float | None] = mapped_column(Float, nullable=True)
    edge: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    news_shift: Mapped[float] = mapped_column(Float, default=0.0)
    model: Mapped[str] = mapped_column(String(20), default="")
    stake: Mapped[float] = mapped_column(Float, default=0.0)
    action: Mapped[str] = mapped_column(String(8), index=True)
    reason_code: Mapped[str] = mapped_column(String(20), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    closing_odds: Mapped[float | None] = mapped_column(Float, nullable=True)
    closing_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(10), index=True)
    home_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    away_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pnl: Mapped[float | None] = mapped_column(Float, nullable=True)
    bankroll_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


def _match_from_row(row: MatchRow) -> Match:
    return Match(
        match_id=row.match_id, league=row.league, sport=Sport(row.sport), kickoff=row.kickoff,
        home_team=row.home_team, away_team=row.away_team,
        home_score=row.home_score, away_score=row.away_score,
    )


class Ledger:
    def __init__(self, url: str):
        options = {"connect_args": {"check_same_thread": False, "timeout": 30}} if url.startswith("sqlite") else {}
        self.engine = create_engine(url, **options)
        self._session = sessionmaker(self.engine, expire_on_commit=False)
        self.lock = threading.RLock()  # satu penulis pada satu waktu (server web multi-thread)
        self._held = threading.local()
        with self._process_lock():  # beberapa layanan bisa menyala bersamaan
            Base.metadata.create_all(self.engine)

    def session(self) -> Session:
        return self._session()

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """Satu penulis keputusan pada satu waktu, juga antarproses (web, Decision API, CLI). Reentrant."""
        if getattr(self._held, "active", False):
            yield
            return
        with self.lock, self._process_lock():
            self._held.active = True
            try:
                yield
            finally:
                self._held.active = False

    @contextmanager
    def _process_lock(self) -> Iterator[None]:
        if self.engine.dialect.name == "postgresql":
            key = {"key": 7_345_221}
            with self.engine.connect() as connection:
                connection.execute(text("SELECT pg_advisory_lock(:key)"), key)
                try:
                    yield
                finally:
                    connection.execute(text("SELECT pg_advisory_unlock(:key)"), key)
                    connection.commit()
            return
        database = self.engine.url.database
        if not database or database == ":memory:":
            yield
            return
        with file_lock(Path(f"{database}.lock")):
            yield

    # ---------- akun ----------
    def create_account(self, name: str, kind: str, initial_bankroll: float, now: datetime) -> AccountRow:
        with self.lock, self.session() as s:
            row = AccountRow(name=name, kind=kind, initial_bankroll=initial_bankroll, created_at=now)
            s.add(row)
            s.commit()
            return row

    def _current_account(self, kind: str) -> AccountRow | None:
        with self.session() as s:
            return s.scalar(
                select(AccountRow)
                .where(AccountRow.kind == kind, AccountRow.archived == 0)
                .order_by(AccountRow.id.desc())
            )

    def active_account(self, initial_bankroll: float, now: datetime, kind: str = "paper") -> AccountRow:
        row = self._current_account(kind)
        if row:
            return row
        with self.exclusive():  # cek ulang: dua permintaan pertama tidak boleh membuat dua akun
            return self._current_account(kind) or self.create_account(kind, kind, initial_bankroll, now)

    def reset_account(self, initial_bankroll: float, now: datetime, kind: str = "paper") -> AccountRow:
        """Akun lama diarsipkan (tidak dihapus)."""
        with self.exclusive():
            with self.session() as s:
                for row in s.scalars(select(AccountRow).where(AccountRow.kind == kind, AccountRow.archived == 0)):
                    row.archived = 1
                s.commit()
            return self.create_account(kind, kind, initial_bankroll, now)

    def accounts(self, kind: str) -> list[AccountRow]:
        """Semua akun jenis ini, termasuk yang diarsipkan; terbaru dulu."""
        with self.session() as s:
            return list(s.scalars(select(AccountRow).where(AccountRow.kind == kind).order_by(AccountRow.id.desc())))

    def account(self, account_id: int) -> AccountRow:
        with self.session() as s:
            row = s.get(AccountRow, account_id)
        if row is None:
            raise KeyError(f"akun {account_id} tidak ditemukan")
        return row

    # ---------- pertandingan, odds, berita ----------
    def upsert_matches(self, matches: Iterable[Match], source: str = "") -> None:
        with self.lock, self.session() as s:
            for m in matches:
                row = s.get(MatchRow, m.match_id)
                if row is None:
                    row = MatchRow(match_id=m.match_id)
                    s.add(row)
                row.league, row.sport, row.kickoff = m.league, m.sport.value, m.kickoff
                row.home_team, row.away_team = m.home_team, m.away_team
                if m.finished:
                    row.home_score, row.away_score = m.home_score, m.away_score
                if source:
                    row.source = source
            s.commit()

    def get_match(self, match_id: str) -> Match | None:
        with self.session() as s:
            row = s.get(MatchRow, match_id)
            return _match_from_row(row) if row else None

    def add_odds(self, quote: OddsQuote, source: str) -> None:
        with self.lock, self.session() as s:
            s.add(OddsRow(source=source, **quote.model_dump()))
            s.commit()

    def matches(self, league: str) -> list[Match]:
        with self.session() as s:
            return [_match_from_row(row) for row in s.scalars(select(MatchRow).where(MatchRow.league == league))]

    def latest_odds(
        self, match_id: str, kind: str = "decision", before: datetime | None = None, source: str | None = None
    ) -> tuple[OddsQuote, str] | None:
        query = select(OddsRow).where(OddsRow.match_id == match_id, OddsRow.kind == kind)
        if before is not None:
            query = query.where(OddsRow.captured_at <= before)
        if source is not None:
            query = query.where(OddsRow.source == source)
        with self.session() as s:
            row = s.scalar(query.order_by(OddsRow.captured_at.desc(), OddsRow.id.desc()))
            if row is None:
                return None
            quote = OddsQuote(
                match_id=row.match_id, bookmaker=row.bookmaker, kind=row.kind, captured_at=row.captured_at,
                home=row.home, draw=row.draw, away=row.away,
            )
            return quote, row.source

    def add_news(self, signals: Iterable[NewsSignal]) -> None:
        with self.lock, self.session() as s:
            for signal in signals:
                s.add(NewsRow(**signal.model_dump()))
            s.commit()

    def news_for(self, match_id: str) -> list[NewsSignal]:
        with self.session() as s:
            rows = s.scalars(select(NewsRow).where(NewsRow.match_id == match_id).order_by(NewsRow.id))
            return [
                NewsSignal(
                    match_id=r.match_id, team=r.team, impact=r.impact, confidence=r.confidence,
                    absent_players=r.absent_players or [], sources=r.sources or [], origin=r.origin, as_of=r.as_of,
                )
                for r in rows
            ]

    def add_sentiment(self, check: Sentiment) -> None:
        with self.lock, self.session() as s:
            s.add(SentimentRow(**check.model_dump()))
            s.commit()

    def sentiment_for(self, match_id: str) -> Sentiment | None:
        """Pengecekan terbaru untuk laga ini."""
        query = select(SentimentRow).where(SentimentRow.match_id == match_id)
        with self.session() as s:
            row = s.scalar(query.order_by(SentimentRow.as_of.desc(), SentimentRow.id.desc()))
            return Sentiment(match_id=row.match_id, home=row.home, away=row.away, sources=row.sources or [],
                             as_of=row.as_of) if row else None

    # ---------- keputusan ----------
    @staticmethod
    def decision_row(account_id: int, d: Decision, sport: Sport, decided_at: datetime) -> DecisionRow:
        return DecisionRow(
            account_id=account_id, match_id=d.match_id, league=d.league, sport=sport.value,
            home_team=d.home_team, away_team=d.away_team, kickoff=d.kickoff, market=d.market,
            selection=d.selection, odds=d.odds, p_model=d.p_model, p_model_base=d.p_model_base,
            p_market=d.p_market, edge=d.edge, confidence=d.confidence, news_shift=d.news_shift, model=d.model,
            stake=d.stake, action=d.action, reason_code=d.reason_code, reason=d.alasan, decided_at=decided_at,
            status="pending" if d.action == "bet" else "skipped",
        )

    def add_rows(self, rows: Sequence[DecisionRow]) -> None:
        with self.lock, self.session() as s:
            s.add_all(rows)
            s.commit()

    def decisions(self, account_id: int, action: str | None = None, status: str | None = None,
                  reason_code: str | None = None) -> list[DecisionRow]:
        query = select(DecisionRow).where(DecisionRow.account_id == account_id)
        if action:
            query = query.where(DecisionRow.action == action)
        if status:
            query = query.where(DecisionRow.status == status)
        if reason_code:
            query = query.where(DecisionRow.reason_code == reason_code)
        with self.session() as s:
            return list(s.scalars(query.order_by(DecisionRow.decided_at, DecisionRow.id)))

    def match_ids_with_bet(self, account_id: int) -> set[str]:
        return {d.match_id for d in self.decisions(account_id, action="bet") if d.status != "void"}

    def equity(self, account_id: int) -> float:
        """Modal awal + laba/rugi yang sudah selesai (stake terbuka belum dikurangi)."""
        initial = self.account(account_id).initial_bankroll
        with self.session() as s:
            pnl = s.scalar(
                select(func.coalesce(func.sum(DecisionRow.pnl), 0.0)).where(
                    DecisionRow.account_id == account_id, DecisionRow.status.in_(SETTLED)
                )
            )
        return initial + float(pnl or 0.0)

    def open_exposure(self, account_id: int) -> float:
        return sum(d.stake for d in self.decisions(account_id, action="bet", status="pending"))

    def day_state(self, account_id: int, now: datetime, tz_name: str) -> DayState:
        """Status risiko hari ini menurut zona waktu lokal."""
        tz = ZoneInfo(tz_name)
        today = to_utc(now).astimezone(tz).date()
        start = datetime.combine(today, time.min, tz).astimezone(timezone.utc)
        end = start + timedelta(days=1)
        initial = self.account(account_id).initial_bankroll
        before = realized = exposure = 0.0
        for d in self.decisions(account_id, action="bet"):
            if d.status in SETTLED and d.settled_at is not None:
                if d.settled_at < start:
                    before += d.pnl or 0.0
                elif d.settled_at < end:
                    realized += d.pnl or 0.0
            if start <= d.decided_at < end and d.status != "void":
                exposure += d.stake
        return DayState(today, initial + before, exposure, realized)

    def set_closing(self, quote: OddsQuote, margin_method: str) -> int:
        """Simpan closing odds pada taruhan laga ini. Return jumlah taruhan yang diperbarui."""
        updated = 0
        with self.lock, self.session() as s:
            rows = s.scalars(
                select(DecisionRow).where(DecisionRow.match_id == quote.match_id, DecisionRow.action == "bet")
            )
            for row in rows:
                if quote.captured_at > row.kickoff:
                    continue  # odds sesudah kickoff bukan closing line
                prices = quote.prices(Sport(row.sport))
                row.closing_odds = prices[row.selection]
                row.closing_prob = fair_probabilities(prices, margin_method)[row.selection]
                updated += 1
            s.commit()
        return updated

    def void_bet(self, decision_id: int, now: datetime, reason: str) -> DecisionRow | None:
        """Batalkan taruhan pending (mis. laga dijadwal ulang): stake kembali, laba/rugi nol."""
        with self.exclusive(), self.session() as s:
            row = s.get(DecisionRow, decision_id)
            if row is None or row.status != "pending":
                return None
            row.status, row.pnl, row.settled_at = "void", 0.0, now
            row.reason = f"{row.reason}; dibatalkan: {reason}"
            s.commit()
            return row

    def settle_match(self, match: Match, now: datetime) -> list[DecisionRow]:
        """Selesaikan semua taruhan pending (semua akun paper) untuk satu laga berskor."""
        if not match.finished:
            raise ValueError("skor belum ada")
        if match.sport is Sport.BASKETBALL and match.result == "draw":
            raise ValueError("skor basket tidak boleh seri")
        settled: list[DecisionRow] = []
        with self.exclusive():
            with self.session() as s:
                rows = list(
                    s.scalars(
                        select(DecisionRow).where(
                            DecisionRow.match_id == match.match_id,
                            DecisionRow.action == "bet",
                            DecisionRow.status == "pending",
                        )
                    )
                )
            for row in rows:
                equity = self.equity(row.account_id)
                won = row.selection == match.result
                pnl = row.stake * (row.odds - 1) if won else -row.stake
                with self.session() as s:
                    current = s.get(DecisionRow, row.id)
                    current.status = "won" if won else "lost"
                    current.pnl = round(pnl, 2)
                    current.home_score, current.away_score = match.home_score, match.away_score
                    current.settled_at = now
                    current.bankroll_after = round(equity + pnl, 2)
                    s.commit()
                    settled.append(current)
        return settled
