"""Mapowanie nazw drużyn: The Odds API -> football-data.co.uk."""
import unicodedata

MAPPING = {
    "E0": {
        "Brighton and Hove Albion": "Brighton", "Coventry City": "Coventry", "Hull City": "Hull",
        "Ipswich Town": "Ipswich", "Leeds United": "Leeds", "Manchester City": "Man City",
        "Manchester United": "Man United", "Newcastle United": "Newcastle",
        "Nottingham Forest": "Nott'm Forest", "Tottenham Hotspur": "Tottenham",
        "West Ham United": "West Ham", "Wolverhampton Wanderers": "Wolves",
        "Leicester City": "Leicester", "Norwich City": "Norwich", "Luton Town": "Luton",
        "Sheffield United": "Sheffield United", "Cardiff City": "Cardiff",
        "Huddersfield Town": "Huddersfield", "West Bromwich Albion": "West Brom",
    },
    "SP1": {
        "Athletic Bilbao": "Ath Bilbao", "Atlético Madrid": "Ath Madrid", "CA Osasuna": "Osasuna",
        "Celta Vigo": "Celta", "Deportivo La Coruña": "La Coruna", "Elche CF": "Elche",
        "Espanyol": "Espanol", "Rayo Vallecano": "Vallecano", "Real Betis": "Betis",
        "Real Racing Club de Santander": "Santander", "Real Sociedad": "Sociedad",
        "Real Oviedo": "Oviedo", "Real Valladolid": "Valladolid", "Cádiz CF": "Cadiz",
        "Granada CF": "Granada", "UD Las Palmas": "Las Palmas", "Almería": "Almeria",
        "Leganés": "Leganes", "SD Eibar": "Eibar", "SD Huesca": "Huesca",
    },
    "I1": {
        "AC Milan": "Milan", "AS Roma": "Roma", "Atalanta BC": "Atalanta", "Inter Milan": "Inter",
        "Hellas Verona": "Verona", "US Salernitana 1919": "Salernitana", "Spezia Calcio": "Spezia",
    },
    "D1": {
        "1. FC Köln": "FC Koln", "Bayer Leverkusen": "Leverkusen", "Borussia Dortmund": "Dortmund",
        "Borussia Monchengladbach": "M'gladbach", "Eintracht Frankfurt": "Ein Frankfurt",
        "FC Schalke 04": "Schalke 04", "FSV Mainz 05": "Mainz", "Hamburger SV": "Hamburg",
        "SC Freiburg": "Freiburg", "SC Paderborn": "Paderborn", "TSG Hoffenheim": "Hoffenheim",
        "VfB Stuttgart": "Stuttgart", "VfL Wolfsburg": "Wolfsburg", "FC St. Pauli": "St Pauli",
        "1. FC Heidenheim": "Heidenheim", "VfL Bochum": "Bochum", "Holstein Kiel": "Holstein Kiel",
        "SV Darmstadt 98": "Darmstadt", "Hertha Berlin": "Hertha",
    },
    "F1": {
        "AS Monaco": "Monaco", "Le Mans FC": "Le Mans", "Paris Saint Germain": "Paris SG",
        "RC Lens": "Lens", "Saint Etienne": "St Etienne", "Clermont": "Clermont",
    },
}


def normalize(name: str) -> str:
    """Bez akcentów, wielkości liter i nadmiarowych spacji."""
    plain = unicodedata.normalize("NFKD", name)
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).casefold().split())


_LOOKUP = {lg: {normalize(k): v for k, v in names.items()} for lg, names in MAPPING.items()}


def map_team(league: str, api_name: str, known: set[str]) -> str | None:
    """Zwraca nazwę z football-data albo None. Nigdy nie zgaduje po podobieństwie."""
    key = normalize(api_name)
    target = _LOOKUP[league].get(key)
    if target is None:
        target = next((k for k in known if normalize(k) == key), None)
    return target if target in known else None
