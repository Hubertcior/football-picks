"""Mapowanie nazw drużyn ze wszystkich źródeł na nazwy z football-data.co.uk."""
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


# Pełne nazwy z football-data.org i OpenLigaDB (szybkie wyniki)
SCORE_NAMES = {
    "E0": {
        "Arsenal FC": "Arsenal", "Aston Villa FC": "Aston Villa", "Chelsea FC": "Chelsea", "Everton FC": "Everton", "Fulham FC": "Fulham",
        "Liverpool FC": "Liverpool", "Manchester City FC": "Man City", "Manchester United FC": "Man United", "Newcastle United FC": "Newcastle",
        "Sunderland AFC": "Sunderland", "Tottenham Hotspur FC": "Tottenham", "Hull City AFC": "Hull", "Leeds United FC": "Leeds",
        "Ipswich Town FC": "Ipswich", "Nottingham Forest FC": "Nott'm Forest", "Crystal Palace FC": "Crystal Palace",
        "Brighton & Hove Albion FC": "Brighton", "Brentford FC": "Brentford", "AFC Bournemouth": "Bournemouth", "Coventry City FC": "Coventry",
    },
    "SP1": {
        "Athletic Club": "Ath Bilbao", "Club Atlético de Madrid": "Ath Madrid", "RCD Espanyol de Barcelona": "Espanol", "FC Barcelona": "Barcelona",
        "Getafe CF": "Getafe", "Málaga CF": "Malaga", "Real Madrid CF": "Real Madrid", "Rayo Vallecano de Madrid": "Vallecano", "Levante UD": "Levante",
        "Real Betis Balompié": "Betis", "Real Sociedad de Fútbol": "Sociedad", "Villarreal CF": "Villarreal", "Valencia CF": "Valencia",
        "Deportivo Alavés": "Alaves", "RC Celta de Vigo": "Celta", "Sevilla FC": "Sevilla", "RC Deportivo La Coruña": "La Coruna",
    },
    "I1": {
        "ACF Fiorentina": "Fiorentina", "Bologna FC 1909": "Bologna", "Cagliari Calcio": "Cagliari", "Genoa CFC": "Genoa",
        "FC Internazionale Milano": "Inter", "Juventus FC": "Juventus", "SS Lazio": "Lazio", "Parma Calcio 1913": "Parma", "SSC Napoli": "Napoli",
        "Udinese Calcio": "Udinese", "Venezia FC": "Venezia", "Frosinone Calcio": "Frosinone", "US Sassuolo Calcio": "Sassuolo", "Torino FC": "Torino",
        "US Lecce": "Lecce", "AC Monza": "Monza", "Como 1907": "Como",
    },
    "D1": {
        "TSG 1899 Hoffenheim": "Hoffenheim", "Bayer 04 Leverkusen": "Leverkusen", "FC Bayern München": "Bayern Munich", "SV Werder Bremen": "Werder Bremen",
        "1. FSV Mainz 05": "Mainz", "FC Augsburg": "Augsburg", "Borussia Mönchengladbach": "M'gladbach", "1. FC Union Berlin": "Union Berlin",
        "SC Paderborn 07": "Paderborn", "SV 07 Elversberg": "Elversberg",
    },
    "F1": {
        "Toulouse FC": "Toulouse", "Stade Brestois 29": "Brest", "Olympique de Marseille": "Marseille", "AJ Auxerre": "Auxerre", "Lille OSC": "Lille",
        "OGC Nice": "Nice", "Olympique Lyonnais": "Lyon", "Paris Saint-Germain FC": "Paris SG", "FC Lorient": "Lorient", "Stade Rennais FC 1901": "Rennes",
        "ES Troyes AC": "Troyes", "Angers SCO": "Angers", "Le Havre AC": "Le Havre", "Racing Club de Lens": "Lens", "AS Monaco FC": "Monaco",
        "RC Strasbourg Alsace": "Strasbourg",
    },
}


def normalize(name: str) -> str:
    """Bez akcentów, wielkości liter i nadmiarowych spacji."""
    plain = unicodedata.normalize("NFKD", name)
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).casefold().split())


_LOOKUP = {lg: {normalize(k): v for k, v in (names | SCORE_NAMES[lg]).items()} for lg, names in MAPPING.items()}


def map_team(league: str, api_name: str, known: set[str]) -> str | None:
    """Zwraca nazwę z football-data albo None. Nigdy nie zgaduje po podobieństwie."""
    key = normalize(api_name)
    target = _LOOKUP[league].get(key)
    if target is None:
        target = next((k for k in known if normalize(k) == key), None)
    return target if target in known else None
