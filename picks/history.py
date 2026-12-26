"""Pobieranie i wczytywanie historii z football-data.co.uk."""
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import requests

from . import config, stats

URL = "https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"
# nazwa u nas -> (kolumna od 2019/20, kolumna do 2018/19); tylko kursy PRZEDMECZOWE
ODDS = {"odds_h": ("AvgH", "BbAvH"), "odds_d": ("AvgD", "BbAvD"), "odds_a": ("AvgA", "BbAvA"),
        "odds_o": ("Avg>2.5", "BbAv>2.5"), "odds_u": ("Avg<2.5", "BbAv<2.5")}


def code(season: int) -> str:
    return f"{season % 100:02d}{(season + 1) % 100:02d}"


def _path(season, league):
    return config.HISTORY_DIR / f"{code(season)}_{league}.csv"


def download(today: date) -> set[str]:
    """Pobiera braki i bieżący sezon. Zwraca ligi, których bieżący sezon jest świeży."""
    config.HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    current = config.season_of(today)
    jobs = [(s, lg) for s in range(config.FIRST_SEASON, current + 1) for lg in config.LEAGUES
            # poprzedni sezon odświeżamy latem, gdy mógł jeszcze nie być kompletny
            if s == current or not _path(s, lg).exists() or (s == current - 1 and today.month in (7, 8))]

    def fetch(job):
        season, league = job
        for _ in range(3):
            try:
                r = requests.get(URL.format(season=code(season), league=league), timeout=30)
                if r.ok and b"HomeTeam" in r.content[:500]:
                    _path(season, league).write_bytes(r.content)
                    return job
                if r.status_code == 404:
                    break
            except requests.RequestException:
                pass
        print(f"UWAGA: nie pobrano {code(season)} {league}")
        return None

    with ThreadPoolExecutor(5) as pool:
        done = {j for j in pool.map(fetch, jobs) if j}
    return {lg for s, lg in done if s == current}


def parse(raw: bytes, season: int, league: str) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig", encoding_errors="replace")
    df = df.dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG"])
    out = pd.DataFrame({
        "league": league, "season": season,
        "date": pd.to_datetime(df["Date"], dayfirst=True, format="mixed").dt.normalize(),
        "home": df["HomeTeam"].str.strip(), "away": df["AwayTeam"].str.strip(),
        "hg": df["FTHG"].astype(float), "ag": df["FTAG"].astype(float),
    })
    for name, col in (("hst", "HST"), ("ast", "AST")):
        out[name] = pd.to_numeric(df[col], errors="coerce") if col in df else float("nan")
    for k, sides in stats.COLUMNS.items():
        for side, cols in zip("ha", sides):
            out[k + side] = sum(pd.to_numeric(df[c], errors="coerce") if c in df else float("nan") for c in cols)
    for name, cols in ODDS.items():
        col = next((c for c in cols if c in df), None)
        out[name] = pd.to_numeric(df[col], errors="coerce") if col else float("nan")
    return out


def load() -> pd.DataFrame:
    frames = []
    for path in sorted(config.HISTORY_DIR.glob("*.csv")):
        season, league = path.stem.split("_")
        frames.append(parse(path.read_bytes(), 2000 + int(season[:2]), league))
    if not frames:
        raise RuntimeError("Brak danych historycznych. Sprawdź połączenie z football-data.co.uk.")
    return pd.concat(frames, ignore_index=True).sort_values(["date", "league", "home"], ignore_index=True)
