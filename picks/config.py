"""Wszystkie ustawienia w jednym miejscu."""
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
HISTORY_DIR = ROOT / "data" / "history"
DB_PATH = ROOT / "data" / "picks.sqlite"
CACHE_PATH = ROOT / "data" / "odds_cache.json"
SCORES_PATH = ROOT / "data" / "szybkie_wyniki.json"
WAITING_PATH = ROOT / "data" / "oczekujace.json"
PAID_PATH = ROOT / "data" / "platne_wyniki.json"  # kiedy ostatnio pytaliśmy o wyniki za kredyty
ODDS_LOG_PATH = ROOT / "data" / "kursy.csv"  # kursy z każdego poranka, do późniejszych pomiarów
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

FIRST_SEASON = 2010      # sezon 2010/11 służy tylko do rozgrzania ratingów
FIRST_TRAIN_SEASON = 2011
BACKTEST_SEASONS = 3

STAKE = 100.0
START_BANKROLL = 10_000.0
MIN_ODDS, MAX_ODDS = 1.8, 2.2
MIN_EDGE = 1.05          # prawdopodobieństwo x kurs musi być WIĘKSZE
MAX_COUPONS = 10         # łącznie single i podwójne
MAX_DOUBLES = 3
MAX_SINGLES = MAX_COUPONS - MAX_DOUBLES
WINDOW_HOURS = 26        # typujemy mecze z najbliższej doby (z zapasem na opóźnienie crona)

MATCH_MINUTES = 110      # po tylu minutach od pierwszego gwizdka pytamy o wynik
OFFER_HOURS = 7 * 24     # mecze, które użytkownik może sam obstawić na stronie
SUGGEST_MIN_ODDS = 1.25   # niższe kursy to zwykle oczywisty faworyt
RESULTS_DAYS = 200       # wyniki udostępniane stronie do rozliczania kuponów użytkownika

MODEL_MARGIN = 0.06      # marża kursów liczonych przez model, podobna do bukmacherskiej
MIN_EXTRA_ODDS, MAX_EXTRA_ODDS = 1.03, 30.0

DAILY_ODDS = ((1.85, 2.2), (1.6, 2.6))  # łączny kurs kuponu dnia; drugi zakres tylko, gdy w pierwszym nic nie ma
DAILY_MIN_LEG = 1.25     # bez groszowych kursów w kuponie dnia
DAILY_MAX_LEGS = 3

TAX_THRESHOLD = 2280.0
TAX_RATE = 0.10
VOID_AFTER_DAYS = 30


def season_of(day: date) -> int:
    """Rok rozpoczęcia sezonu; nowy sezon zaczyna się w lipcu."""
    return day.year if day.month >= 7 else day.year - 1
