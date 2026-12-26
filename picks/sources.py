"""Źródła szybkich wyników. Każde oddaje to samo: (liga, początek meczu, gospodarz, gość, gole, gole).

Nazwy drużyn są tu jeszcze takie, jak w źródle; na nasze zamienia je teams.map_team.
"""
import os
from datetime import datetime, timedelta

import requests

from . import config, odds_api

SourceError = odds_api.OddsError  # komunikat nigdy nie zawiera adresu ani klucza
COMPETITIONS = {"E0": "PL", "SP1": "PD", "I1": "SA", "D1": "BL1", "F1": "FL1"}


def _json(url: str, **kwargs):
    try:
        r = requests.get(url, timeout=30, **kwargs)
        if r.status_code != 200:  # 403 zły klucz, 429 wyczerpany limit
            raise SourceError(f"HTTP {r.status_code}")
        return r.json()
    except requests.RequestException as e:  # także odpowiedź, która nie jest JSON-em
        raise SourceError(f"błąd połączenia: {type(e).__name__}") from None


def football_data(leagues: list[str], now: datetime):
    """football-data.org: wszystkie ligi w jednym zapytaniu."""
    key = os.environ.get("FOOTBALL_DATA_KEY", "").strip()
    if not key:
        raise SourceError("brak FOOTBALL_DATA_KEY")
    data = _json("https://api.football-data.org/v4/matches", headers={"X-Auth-Token": key}, params={
        "competitions": ",".join(COMPETITIONS[lg] for lg in leagues),
        "dateFrom": (now - timedelta(days=3)).date().isoformat(), "dateTo": (now + timedelta(days=1)).date().isoformat()})
    ours = {code: lg for lg, code in COMPETITIONS.items()}
    return [(ours[m["competition"]["code"]], odds_api.parse_time(m["utcDate"]), m["homeTeam"]["name"], m["awayTeam"]["name"],
             m["score"]["fullTime"]["home"], m["score"]["fullTime"]["away"])
            for m in data["matches"] if m["status"] == "FINISHED" and m["score"]["fullTime"]["home"] is not None], None


def openligadb(leagues: list[str], now: datetime):
    """OpenLigaDB: Bundesliga bez klucza, wyniki wpisuje społeczność."""
    season = config.season_of(now.date())
    out = []
    for m in _json(f"https://api.openligadb.de/getmatchdata/bl1/{season}"):
        final = next((r for r in m["matchResults"] if r["resultTypeID"] == 2), None)
        kickoff = odds_api.parse_time(m["matchDateTimeUTC"])
        if m["matchIsFinished"] and final and kickoff > now - timedelta(days=3):
            out.append(("D1", kickoff, m["team1"]["teamName"], m["team2"]["teamName"], final["pointsTeam1"], final["pointsTeam2"]))
    return out, None


def the_odds_api(leagues: list[str], now: datetime):
    """The Odds API: 2 kredyty za ligę, z tej samej puli co kursy."""
    out, left = [], None
    for league in leagues:
        events, left = odds_api._get(f"{config.LEAGUES[league][0]}/scores", daysFrom=3)
        for e in events:
            goals = {s["name"]: s["score"] for s in e.get("scores") or []}
            if e["completed"] and {e["home_team"], e["away_team"]} <= set(goals):
                out.append((league, odds_api.parse_time(e["commence_time"]), e["home_team"], e["away_team"], goals[e["home_team"]], goals[e["away_team"]]))
    return out, int(float(left)) if left else None


# Kolejność pytania: (nazwa, funkcja, ligi, czy wszystkie ligi jednym zapytaniem, czy płatne kredytami)
SOURCES = [
    ("football-data.org", football_data, set(COMPETITIONS), True, False),
    ("OpenLigaDB", openligadb, {"D1"}, True, False),
    ("The Odds API", the_odds_api, set(COMPETITIONS), False, True),
]
