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

# Nama negara di TheSportsDB -> kode openfootball.
COUNTRY_CODES: dict[str, str] = {
    "Albania": "ALB", "Andorra": "AND", "Armenia": "ARM", "Austria": "AUT", "Azerbaijan": "AZE", "Belarus": "BLR",
    "Belgium": "BEL", "Bosnia": "BIH", "Bosnia and Herzegovina": "BIH", "Bosnia-Herzegovina": "BIH",
    "Bulgaria": "BUL", "Croatia": "CRO", "Cyprus": "CYP", "Czech Republic": "CZE", "Czechia": "CZE",
    "Denmark": "DEN", "England": "ENG", "Estonia": "EST", "Faroe Islands": "FRO", "Finland": "FIN", "France": "FRA",
    "Georgia": "GEO", "Germany": "GER", "Gibraltar": "GIB", "Greece": "GRE", "Hungary": "HUN", "Iceland": "ISL",
    "Ireland": "IRL", "Israel": "ISR", "Italy": "ITA", "Kazakhstan": "KAZ", "Kosovo": "KOS", "Latvia": "LVA",
    "Liechtenstein": "LIE", "Lithuania": "LTU", "Luxembourg": "LUX", "Malta": "MLT", "Moldova": "MDA",
    "Montenegro": "MNE", "Netherlands": "NED", "North Macedonia": "MKD", "Northern Ireland": "NIR", "Norway": "NOR",
    "Poland": "POL", "Portugal": "POR", "Republic of Ireland": "IRL", "Romania": "ROU", "San Marino": "SMR",
    "Scotland": "SCO", "Serbia": "SRB", "Slovakia": "SVK", "Slovenia": "SVN", "Spain": "ESP", "Sweden": "SWE",
    "Switzerland": "SUI", "The Netherlands": "NED", "Turkey": "TUR", "Türkiye": "TUR", "Ukraine": "UKR",
    "Wales": "WAL",
}

# Klub Eropa: nama baku -> ejaan lain (nama resmi di openfootball, nama di The Odds API). Huruf besar, aksen, tanda
# baca, dan singkatan di _DROP_TOKENS diabaikan, jadi tuple kosong cukup untuk membakukan aksennya saja.
_EUROPE: dict[str, tuple[str, ...]] = {
    # Italia
    "AC Milan": ("Milan",), "Atalanta": ("Atalanta BC",), "Bologna": ("Bologna FC 1909",),
    "Cagliari": ("Cagliari Calcio",), "Como": ("Como 1907",), "Cremonese": ("US Cremonese",),
    "Fiorentina": ("ACF Fiorentina",), "Frosinone": ("Frosinone Calcio",), "Genoa": ("Genoa CFC",),
    "Hellas Verona": ("Verona",), "Inter Milan": ("FC Internazionale Milano", "Internazionale", "Inter"),
    "Lazio": ("SS Lazio", "Lazio Roma"), "Lecce": ("US Lecce",), "Monza": ("AC Monza",), "Napoli": ("SSC Napoli",),
    "Parma": ("Parma Calcio 1913", "Parma Calcio"), "Pisa": ("AC Pisa 1909", "Pisa SC"), "Roma": ("AS Roma",),
    "Sassuolo": ("US Sassuolo Calcio", "US Sassuolo"), "Udinese": ("Udinese Calcio",),
    # Jerman
    "Bayer Leverkusen": ("Bayer 04 Leverkusen",), "Bayern Munich": ("FC Bayern München", "Bayern"),
    "Bochum": ("VfL Bochum 1848", "VfL Bochum"),
    "Elversberg": ("SV 07 Elversberg", "SV Elversberg"), "Freiburg": ("SC Freiburg",),
    "Hamburg": ("Hamburger SV",), "Heidenheim": ("1. FC Heidenheim 1846", "1. FC Heidenheim"),
    "Hoffenheim": ("TSG 1899 Hoffenheim", "1899 Hoffenheim", "TSG Hoffenheim"), "Köln": ("1. FC Köln", "FC Cologne"),
    "Mainz": ("1. FSV Mainz 05", "FSV Mainz 05", "Mainz 05"), "Paderborn": ("SC Paderborn 07", "SC Paderborn"),
    "RB Leipzig": ("RasenBallsport Leipzig",), "Schalke 04": ("Schalke",), "St. Pauli": ("FC St. Pauli 1910",),
    "Stuttgart": ("VfB Stuttgart",), "Union Berlin": ("1. FC Union Berlin",), "Werder Bremen": ("SV Werder Bremen",),
    "Wolfsburg": ("VfL Wolfsburg",),
    # Prancis
    "Angers": ("Angers SCO",), "Auxerre": ("AJ Auxerre",), "Brest": ("Stade Brestois 29", "Stade Brestois"),
    "Le Havre": ("Le Havre AC",), "Lens": ("Racing Club de Lens",), "Lille": ("Lille OSC", "LOSC Lille"),
    "Lyon": ("Olympique Lyonnais", "Olympique Lyon"), "Marseille": ("Olympique de Marseille", "Olympique Marseille"),
    "Monaco": ("AS Monaco FC",), "Montpellier": ("Montpellier HSC",), "Nice": ("OGC Nice",), "Paris FC": (),
    "Paris Saint-Germain": ("Paris Saint Germain", "Paris SG", "PSG"), "Reims": ("Stade de Reims",),
    "Rennes": ("Stade Rennais FC 1901", "Stade Rennais"), "Saint-Étienne": ("AS Saint-Étienne", "Saint Etienne"),
    "Strasbourg": ("RC Strasbourg Alsace",), "Troyes": ("ES Troyes AC",),
    # Portugal
    "Académico de Viseu": ("Académico Viseu",), "Benfica": ("Sport Lisboa e Benfica", "SL Benfica"),
    "Braga": ("Sporting Clube de Braga", "Sporting Braga", "SC Braga"), "Casa Pia": ("Casa Pia AC",),
    "Estoril": ("GD Estoril Praia", "Estoril Praia"), "Estrela da Amadora": ("Estrela Amadora", "CF Estrela"),
    "Farense": ("SC Farense",), "Marítimo": ("CS Marítimo",), "Nacional": ("Nacional de Madeira",),
    "Sporting CP": ("Sporting Clube de Portugal", "Sporting Lisbon", "Sporting"),
    "Vitória Guimarães": ("Vitória SC", "Vitória de Guimarães"),
    # Belanda
    "AZ Alkmaar": ("AZ",), "Cambuur": ("SC Cambuur-Leeuwarden", "SC Cambuur"), "Excelsior": ("SBV Excelsior",),
    "Feyenoord": ("Feyenoord Rotterdam",), "Heerenveen": ("SC Heerenveen",), "Heracles": ("Heracles Almelo",),
    "NEC Nijmegen": ("NEC",), "PSV Eindhoven": ("PSV",), "Telstar": ("Telstar 1963",),
    "Twente": ("FC Twente '65", "Twente Enschede"), "Willem II": ("Willem II Tilburg",),
    # Belgia
    "Anderlecht": ("RSC Anderlecht",), "Antwerp": ("Royal Antwerp FC",), "Beerschot": ("K Beerschot VA",),
    "Charleroi": ("Sporting Charleroi",), "Club Brugge": ("Club Brugge KV", "Club Bruges"),
    "Dender": ("FCV Dender EH",), "Genk": ("KRC Genk",), "Gent": ("KAA Gent",), "Kortrijk": ("KV Kortrijk",),
    "La Louvière": ("RAAL La Louviére", "RAAL La Louvière"), "Mechelen": ("KV Mechelen",),
    "OH Leuven": ("Oud-Heverlee Leuven",), "Sint-Truiden": ("Sint-Truidense VV", "Sint Truiden"),
    "Union Saint-Gilloise": ("Royale Union Saint-Gilloise", "Union Saint Gilloise", "Union St.-Gilloise"),
    "Westerlo": ("KVC Westerlo",), "Zulte Waregem": ("SV Zulte Waregem",),
    # Turki
    "Başakşehir": ("İstanbul Başakşehir",), "Beşiktaş": (), "Fenerbahçe": (), "Karagümrük": ("Fatih Karagümrük",),
    "Rizespor": ("Çaykur Rizespor",),
    # Negara lain yang sering main di Eropa
    "AEK Athens": ("AEK Athen",), "APOEL": ("APOEL Nikosia", "APOEL Nicosia"), "Austria Vienna": ("Austria Wien",),
    "Basel": ("FC Basel 1893",), "Bodø/Glimt": (), "Copenhagen": ("FC København",),
    "Crvena Zvezda": ("Red Star Belgrade",),
    "Dinamo Zagreb": ("GNK Dinamo Zagreb",), "Dynamo Kyiv": ("Dinamo Kiev", "Dynamo Kiev"),
    "Drita": ("Drita Gjilan", "KF Drita"), "Egnatia": ("Egnatia Rrogozhine",),
    "Ferencváros": ("Ferencvárosi TC",), "Flora Tallinn": ("FC Flora",), "Heart of Midlothian": ("Hearts",),
    "Kairat Almaty": ("Kairat",), "KuPS": ("Kuopion PS",), "LASK": ("LASK Linz",), "Legia Warsaw": ("Legia Warszawa",),
    "Ludogorets": ("PFC Ludogorets Razgrad", "Ludogorets Razgrad"),
    "Malmö": ("Malmö FF",), "Olympiacos": ("PAE Olympiakos SFP", "Olympiakos Piraeus", "Olympiakos"),
    "Omonia Nicosia": ("Omonia Nikosia",), "PAOK": ("PAOK Saloniki",), "Pafos": ("Paphos FC",),
    "Petrocub Hîncești": ("CS Petrocub",), "Universitatea Craiova": ("CS Universitatea Craiova",),
    "Qarabağ": ("Qarabağ Ağdam FK",), "Rapid Vienna": ("Rapid Wien",),
    "Red Bull Salzburg": ("RB Salzburg", "Salzburg"), "Rijeka": ("HNK Rijeka",), "Sabah Baku": ("Sabah FK",),
    "Slavia Prague": ("SK Slavia Praha",), "Sparta Prague": ("AC Sparta Praha", "Sparta Praha"),
    "Young Boys": ("BSC Young Boys",),
    # Klub kecil babak kualifikasi yang ditulis berbeda oleh dua sumber data
    "Atlètic d'Escaldes": ("Atlétic Escaldes",), "Auda": ("Auda Kekava",), "CSKA 1948": ("CSKA 1948 Sofia",),
    "DAC 1904": ("DAC 1904 Dunajská Streda",), "Dečić": ("Dečić Tuzi",), "FCI Levadia": ("Levadia Tallinn",),
    "Hamrun Spartans": ("Ħamrun Spartans",), "Häcken": (), "Ilves": ("Ilves Tampere",), "KF Ballkani": ("Ballkani",),
    "KF Malisheva": ("Malisheva",), "La Fiorita": ("SP La Fiorita",), "Milsami": ("Milsami Orhei",),
    "Paks": ("Paksi SE",), "Partizan": ("Partizan Belgrade",), "Pyunik": ("Pyunik Yerevan",),
    "SS Virtus": ("Virtus",), "Sheriff Tiraspol": ("Sheriff",), "Shkëndija": ("KF Shkëndija 79",), "St Joseph's": (),
    "Stjarnan": ("UMF Stjarnan",), "Tobyl Kostanay": ("Tobol",), "Tromsø": ("Tromsø IL",), "Valur": ("Valur Reykjavík",),
    "Vllaznia": ("Vllaznia Shkodër",), "Víkingur Gøta": ("Víkingur",), "Zimbru": ("Zimbru Chișinău",), "Zira": ("Zirə",),
    "Žalgiris": ("Žalgiris Vilnius",),
}

# Julukan yang juga dipakai tim cabang lain (San Antonio Spurs).
_SOCCER_ALIASES: dict[str, str] = {"spurs": "Tottenham Hotspur"}

# Singkatan bentuk klub: Inggris, Spanyol (RC Celta, UD Las Palmas, CA Osasuna), dan Eropa utara/timur.
_DROP_TOKENS = {"fc", "afc", "cf", "ca", "cd", "rc", "rcd", "sd", "ud", "fk", "sk", "nk", "bk", "if"}
# Huruf yang tidak terurai menjadi huruf dasar + aksen.
_LETTERS = str.maketrans({"ø": "o", "Ø": "O", "ı": "i", "ł": "l", "Ł": "L", "đ": "d", "ß": "ss", "æ": "ae", "ə": "e"})


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.translate(_LETTERS)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]+", "", text.lower().replace("&", " and "))


def _key(name: str) -> str:
    return " ".join(t for t in _plain(name).split() if t not in _DROP_TOKENS)


_ALIASES.update({_key(variant): name for name, variants in _EUROPE.items() for variant in (name, *variants)})


def canonical_team(name: str, sport: str | None = None) -> str:
    """Nama baku. Nama yang tidak dikenal dikembalikan tanpa singkatan klub (FC, AFC, UD, ...)."""
    key = _key(name)
    if key in _ALIASES:
        return _ALIASES[key]
    if sport != "basketball" and key in _SOCCER_ALIASES:
        return _SOCCER_ALIASES[key]
    cleaned = " ".join(t for t in name.split() if _plain(t) not in _DROP_TOKENS)
    return cleaned.strip() or name.strip()


def same_team(a: str, b: str) -> bool:
    return _key(canonical_team(a)) == _key(canonical_team(b))


def slug(name: str) -> str:
    return _key(canonical_team(name)).replace(" ", "-")


def make_match_id(league: str, kickoff, home: str, away: str) -> str:
    return f"{league}:{kickoff:%Y%m%d}:{slug(home)}-vs-{slug(away)}"
