"""Wszystkie ustawienia w jednym miejscu."""
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
HISTORY_DIR = ROOT / "data" / "history"
DB_PATH = ROOT / "data" / "picks.sqlite"
CACHE_PATH = ROOT / "data" / "odds_cache.json"
SCORES_PATH = ROOT / "data" / "szybkie_wyniki.json"
UNMAPPED_PATH = ROOT / "data" / "niedopasowane.txt"
WEB_DATA = ROOT / "docs" / "data"
REPORT_PATH = ROOT / "raport.md"

WARSAW = ZoneInfo("Europe/Warsaw")
LONDON = ZoneInfo("Europe/London")  # daty w football-data.co.uk są brytyjskie

LEAGUES = {
    "E0": ("soccer_epl", "Premier League"),
    "SP1": ("soccer_spain_la_liga", "La Liga"),
    "I1": ("soccer_italy_serie_a", "Serie A"),
    "D1": ("soccer_germany_bundesliga", "Bundesliga"),
    "F1": ("soccer_france_ligue_one", "Ligue 1"),
}

FIRST_SEASON = 2018      # sezon 2018/19 służy tylko do rozgrzania ratingów
FIRST_TRAIN_SEASON = 2019
BACKTEST_SEASONS = 3

STAKE = 100.0
START_BANKROLL = 10_000.0
MIN_ODDS, MAX_ODDS = 1.8, 2.2
MIN_EDGE = 1.05          # prawdopodobieństwo x kurs musi być WIĘKSZE
MAX_COUPONS = 10         # łącznie single i podwójne
MAX_DOUBLES = 3
MAX_SINGLES = MAX_COUPONS - MAX_DOUBLES
WINDOW_HOURS = 26        # typujemy mecze z najbliższej doby (z zapasem na opóźnienie crona)

OFFER_HOURS = 7 * 24     # mecze, które użytkownik może sam obstawić na stronie
SUGGEST_MIN_ODDS = 1.5   # niższe kursy to zwykle oczywisty faworyt
RESULTS_DAYS = 200       # wyniki udostępniane stronie do rozliczania kuponów użytkownika

TAX_THRESHOLD = 2280.0
TAX_RATE = 0.10
VOID_AFTER_DAYS = 30


def season_of(day: date) -> int:
    """Rok rozpoczęcia sezonu; nowy sezon zaczyna się w lipcu."""
    return day.year if day.month >= 7 else day.year - 1
