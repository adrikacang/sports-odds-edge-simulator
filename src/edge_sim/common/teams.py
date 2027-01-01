"""Penyamaan nama tim antar sumber data (openfootball, FPL, The Odds API, TheSportsDB)."""

from __future__ import annotations

import re
import unicodedata

_ALIASES: dict[str, str] = {
    # Premier League
    "man city": "Manchester City",
    "man utd": "Manchester United",
    "man united": "Manchester United",
    "nottm forest": "Nottingham Forest",
    "nott forest": "Nottingham Forest",
    "wolves": "Wolverhampton Wanderers",
    "wolverhampton": "Wolverhampton Wanderers",
    "tottenham": "Tottenham Hotspur",
    "newcastle": "Newcastle United",
    "leeds": "Leeds United",
    "west ham": "West Ham United",
    "brighton": "Brighton and Hove Albion",
    "brighton hove albion": "Brighton and Hove Albion",
    "brighton and hove albion": "Brighton and Hove Albion",
    "coventry": "Coventry City",
    "hull": "Hull City",
    "ipswich": "Ipswich Town",
    "leicester": "Leicester City",
    "luton": "Luton Town",
    "sheffield utd": "Sheffield United",
    "bournemouth": "Bournemouth",
    "sunderland": "Sunderland",
    # Championship
    "qpr": "Queens Park Rangers",
    "west brom": "West Bromwich Albion",
    "sheffield wed": "Sheffield Wednesday",
    "birmingham": "Birmingham City",
    "blackburn": "Blackburn Rovers",
    "bolton": "Bolton Wanderers",
    "cardiff": "Cardiff City",
    "charlton": "Charlton Athletic",
    "derby": "Derby County",
    "lincoln": "Lincoln City",
    "norwich": "Norwich City",
    "oxford": "Oxford United",
    "plymouth": "Plymouth Argyle",
    "preston": "Preston North End",
    "stoke": "Stoke City",
    "swansea": "Swansea City",
    # La Liga: nama resmi (openfootball) dan nama pendek (TheSportsDB, The Odds API)
    "alaves": "Alavés",
    "deportivo alaves": "Alavés",
    "almeria": "Almería",
    "athletic club": "Athletic Bilbao",
    "atletico madrid": "Atlético Madrid",
    "atletico de madrid": "Atlético Madrid",
    "club atletico de madrid": "Atlético Madrid",
    "cadiz": "Cádiz",
    "celta": "Celta Vigo",
    "celta de vigo": "Celta Vigo",
    "deportivo la coruna": "Deportivo La Coruña",
    "deportivo de la coruna": "Deportivo La Coruña",
    "deportivo de a coruna": "Deportivo La Coruña",
    "espanyol de barcelona": "Espanyol",
    "leganes": "Leganés",
    "malaga": "Málaga",
    "racing santander": "Racing Santander",
    "racing de santander": "Racing Santander",
    "real racing club de santander": "Racing Santander",
    "rayo vallecano de madrid": "Rayo Vallecano",
    "betis": "Real Betis",
    "real betis balompie": "Real Betis",
    "oviedo": "Real Oviedo",
    "real sociedad de futbol": "Real Sociedad",
    "valladolid": "Real Valladolid",
    # NBA
    "la clippers": "Los Angeles Clippers",
    "la lakers": "Los Angeles Lakers",
}

# Julukan yang juga dipakai tim cabang lain (San Antonio Spurs).
_SOCCER_ALIASES: dict[str, str] = {"spurs": "Tottenham Hotspur"}

# Singkatan bentuk klub, termasuk awalan Spanyol (RC Celta, UD Las Palmas, CA Osasuna).
_DROP_TOKENS = {"fc", "afc", "cf", "ca", "cd", "rc", "rcd", "sd", "ud"}


def _key(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9 ]+", "", text)
    return " ".join(t for t in text.split() if t not in _DROP_TOKENS)


def canonical_team(name: str, sport: str | None = None) -> str:
    """Nama baku. Nama yang tidak dikenal dikembalikan tanpa singkatan klub (FC, AFC, UD, ...)."""
    key = _key(name)
    if key in _ALIASES:
        return _ALIASES[key]
    if sport != "basketball" and key in _SOCCER_ALIASES:
        return _SOCCER_ALIASES[key]
    cleaned = " ".join(t for t in name.split() if t.lower().strip(".") not in _DROP_TOKENS)
    return cleaned.strip() or name.strip()


def same_team(a: str, b: str) -> bool:
    return _key(canonical_team(a)) == _key(canonical_team(b))


def slug(name: str) -> str:
    return _key(canonical_team(name)).replace(" ", "-")


def make_match_id(league: str, kickoff, home: str, away: str) -> str:
    return f"{league}:{kickoff:%Y%m%d}:{slug(home)}-vs-{slug(away)}"
