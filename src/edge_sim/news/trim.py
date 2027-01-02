"""Penyaringan teks sebelum LLM: relevan, baru, unik, pendek. Di sinilah token dihemat."""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from ..common.teams import canonical_team
from .sources import Article

MAX_AGE = timedelta(days=7)
_ITEM_CHARS = 400  # satu artikel tidak boleh menghabiskan seluruh jatah

KEYWORDS = re.compile(
    r"\b(injur(?:y|ies|ed)|ruled out|doubts?|doubtful|fitness|sidelined|suspend(?:s|ed)?|suspensions?"
    r"|ban(?:s|ned)?|line-?ups?|miss(?:es|ed|ing)?|absent(?:ees?)?|absences?|return(?:s|ed|ing)?"
    r"|cedera|absen|skorsing|diskors|sanksi|akumulasi kartu|diragukan|pulih|menepi|susunan pemain)\b",
    re.IGNORECASE,
)

# Hanya alias yang tidak ambigu: "City"/"United" polos sengaja tidak ada.
_ALIASES: dict[str, tuple[str, ...]] = {
    "Manchester City": ("Man City",),
    "Manchester United": ("Man Utd", "Man United"),
    "Tottenham Hotspur": ("Tottenham", "Spurs"),
    "Wolverhampton Wanderers": ("Wolves", "Wolverhampton"),
    "Nottingham Forest": ("Nott'm Forest", "Forest"),
    "Newcastle United": ("Newcastle",),
    "West Ham United": ("West Ham",),
    "Brighton and Hove Albion": ("Brighton",),
    "Leeds United": ("Leeds",),
    "Leicester City": ("Leicester",),
    "Ipswich Town": ("Ipswich",),
    "Coventry City": ("Coventry",),
    "Hull City": ("Hull",),
    "Luton Town": ("Luton",),
    "Aston Villa": ("Villa",),
    # Championship
    "Birmingham City": ("Birmingham",),
    "Blackburn Rovers": ("Blackburn",),
    "Bolton Wanderers": ("Bolton",),
    "Cardiff City": ("Cardiff",),
    "Charlton Athletic": ("Charlton",),
    "Norwich City": ("Norwich",),
    "Preston North End": ("Preston",),
    "Queens Park Rangers": ("QPR",),
    "Sheffield United": ("Sheff Utd",),
    "Sheffield Wednesday": ("Sheff Wed",),
    "Stoke City": ("Stoke",),
    "Swansea City": ("Swansea",),
    "West Bromwich Albion": ("West Brom",),
    # La Liga
    "Athletic Bilbao": ("Athletic Club",),
    "Atlético Madrid": ("Atlético", "Atleti"),
    "Barcelona": ("Barça",),
    "Celta Vigo": ("Celta",),
    "Rayo Vallecano": ("Rayo",),
    "Real Betis": ("Betis",),
    # Liga Champions. "Inter", "Sporting", dan "Sabah" polos sengaja tidak ada (Inter Miami, sporting director, koran Sabah).
    "AEK Athens": ("AEK",),
    "Bayern Munich": ("Bayern",),
    "Bodø/Glimt": ("Bodo/Glimt", "Bodo Glimt"),
    "Borussia Dortmund": ("Dortmund",),
    "Club Brugge": ("Club Bruges", "Bruges"),
    "Inter Milan": ("Internazionale",),
    "PSV Eindhoven": ("PSV",),
    "Paris Saint-Germain": ("Paris St-Germain", "Paris Saint Germain", "PSG"),
    "RB Leipzig": ("Leipzig",),
    "Sabah Baku": ("Sabah FK",),
    "Shakhtar Donetsk": ("Shakhtar",),
    "Slavia Prague": ("Slavia",),
    "Slovan Bratislava": ("Slovan",),
    "Sporting CP": ("Sporting Lisbon",),
    # Indonesia dan NBA
    "Borneo Samarinda": ("Borneo FC",),
    "Portland Trail Blazers": ("Trail Blazers", "Blazers"),
}


def team_aliases(team: str, sport: str = "soccer") -> list[str]:
    canonical = canonical_team(team)
    names = {team, canonical, *_ALIASES.get(canonical, ())}
    words = canonical.split()
    if len(words) > 1:
        if sport == "basketball":
            names.add(words[-1])  # Lakers, Celtics, ...
        elif words[0].startswith(("Pers", "PS")) or words[0] == "Arema":
            names.add(words[0])  # Persib, Persija, PSM, ...
    names |= {_unaccent(n) for n in names}  # media berbahasa Inggris menulis "Atletico", "Malaga"
    return sorted((n for n in names if n), key=len, reverse=True)


def mentions_team(text: str, aliases: list[str]) -> bool:
    for alias in aliases:
        flags = re.IGNORECASE if " " in alias else 0  # alias satu kata peka huruf besar
        if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text, flags):
            return True
    return False


def clean_text(raw: str) -> str:
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html.unescape(raw or ""))
    text = re.sub(r"<[^>]*>", " ", text)
    text = html.unescape(text).replace("<", " ").replace(">", " ").replace("\u2019", "'")
    return " ".join(text.split())


def _unaccent(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def fold(text: str) -> str:
    return _unaccent(text).lower()


_BYLINE = re.compile(r"(written|story|published|updated|image|source|by)\b", re.IGNORECASE)


def focus(title: str, snippet: str) -> str:
    """Padatkan cuplikan pencarian: judul berulang, byline, dan menu dibuang; baris berkata kunci didahulukan."""
    key = fold(clean_text(title))
    lines = []
    for raw in snippet.splitlines():
        line = clean_text(raw).lstrip("#*->\u2022 ")
        repeated = fold(line) in key or (key in fold(line) and len(line) < len(key) + 40)
        menu = len(line) < 25 and not KEYWORDS.search(line) and not re.search("[:,]", line)
        if not (repeated or menu or _BYLINE.match(line)):
            lines.append(line)
    return " ".join(sorted(lines, key=lambda line: not KEYWORDS.search(line)))


def _same_title(a: str, b: str) -> bool:
    ta, tb = set(re.findall(r"\w+", a)), set(re.findall(r"\w+", b))
    jaccard = len(ta & tb) / len(ta | tb) if ta | tb else 1.0
    return jaccard >= 0.8 or SequenceMatcher(None, a, b).ratio() >= 0.9


def relevant_articles(
    articles: list[Article], teams: str | tuple[str, ...], now: datetime, *, sport: str = "soccer",
    max_articles: int = 5, any_topic: bool = False,
) -> list[Article]:
    """Artikel minggu ini tentang salah satu tim. Kecuali `any_topic`, harus soal ketersediaan pemain."""
    names = (teams,) if isinstance(teams, str) else teams
    aliases = [alias for team in names for alias in team_aliases(team, sport)]
    picked: list[Article] = []
    titles: list[str] = []
    for item in sorted(articles, key=lambda a: a.published, reverse=True):
        if not -timedelta(days=1) <= now - item.published <= MAX_AGE:
            continue
        title, summary = clean_text(item.title), clean_text(item.summary)
        text = f"{title}. {summary}"
        if re.search(r"\b(women'?s?|WSL|putri)\b", title, re.IGNORECASE):
            continue
        if not (mentions_team(text, aliases) and (any_topic or KEYWORDS.search(text))):
            continue
        key = fold(title)
        if any(_same_title(key, other) for other in titles):
            continue
        titles.append(key)
        picked.append(Article(title, summary, item.link, item.published))
        if len(picked) >= max_articles:
            break
    return picked


def keyword_paragraphs(page: str) -> str:
    paragraphs = (clean_text(p) for p in re.findall(r"(?is)<p\b[^>]*>(.*?)</p>", page))
    return " ".join(p for p in paragraphs if KEYWORDS.search(p))


def build_text(articles: list[Article], max_chars: int) -> tuple[str, list[str]]:
    """Gabungkan artikel (terbaru dulu) hingga batas karakter; kembalikan juga tautan terpakai."""
    lines: list[str] = []
    links: list[str] = []
    used = 0
    for item in articles:
        line = f"- {item.published:%Y-%m-%d} {item.title}. {item.summary}"[:_ITEM_CHARS].rstrip()
        room = max_chars - used - (1 if lines else 0)
        if room < 40:
            break
        line = line[:room].rstrip()
        used += len(line) + (1 if lines else 0)
        lines.append(line)
        if item.link.startswith(("http://", "https://")):
            links.append(item.link)
    return "\n".join(lines), links
