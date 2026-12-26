"""Szybkie wyniki z The Odds API do nocnego rozliczania.

Służą tylko do rozliczeń. Model uczy się wyłącznie na football-data.co.uk, a gdy tam pojawi się
wynik tego samego meczu, to on ma pierwszeństwo.
"""
import json
from datetime import datetime

import pandas as pd

from . import config, odds_api
from .teams import map_team

FIELDS = ["league", "date", "home", "away", "hg", "ag"]


def _saved() -> list[list]:
    return json.loads(config.SCORES_PATH.read_text(encoding="utf-8")) if config.SCORES_PATH.exists() else []


def with_scores(hist: pd.DataFrame) -> pd.DataFrame:
    """Historia uzupełniona o szybkie wyniki, których jeszcze w niej nie ma."""
    extra = pd.DataFrame(_saved(), columns=FIELDS)
    if extra.empty:
        return hist
    extra["date"] = pd.to_datetime(extra["date"])
    known: dict = {}
    for r in hist[hist.date >= extra.date.min() - pd.Timedelta(days=1)].itertuples():
        known.setdefault((r.league, r.home, r.away), []).append(r.date)
    new = [not any(abs((d - r.date).days) <= 1 for d in known.get((r.league, r.home, r.away), []))
           for r in extra.itertuples()]
    return pd.concat([hist, extra[new].astype({"hg": float, "ag": float})], ignore_index=True)


def fetch(hist: pd.DataFrame, now: datetime) -> tuple[int, list[str], int | None]:
    """Dopisuje wyniki zakończonych meczów z oferty. Płaci (2 kredyty) tylko za ligi, w których na coś czekamy."""
    offers = config.WEB_DATA / "offers.json"
    matches = json.loads(offers.read_text(encoding="utf-8"))["matches"] if offers.exists() else []
    current = with_scores(hist)
    done = {(r.league, r.date.date().isoformat(), r.home, r.away) for r in current[current.hg.notna()].itertuples()}
    waiting = {m["league"] for m in matches if odds_api.parse_time(m["kickoff"]) <= now
               and (m["league"], m["date"], m["home"], m["away"]) not in done}
    saved, errors, remaining, count = _saved(), [], None, 0
    for league in sorted(waiting):
        try:
            events, left = odds_api._get(f"{config.LEAGUES[league][0]}/scores", daysFrom=3)
        except odds_api.OddsError as e:
            errors.append(f"{league}: {e}")
            continue
        remaining = int(float(left)) if left else remaining
        h = hist[hist.league == league]
        known = set(h.home) | set(h.away)
        for e in events:
            goals = {s["name"]: s["score"] for s in e.get("scores") or []}
            home, away = (map_team(league, e[k], known) for k in ("home_team", "away_team"))
            if not e["completed"] or not home or not away or not {e["home_team"], e["away_team"]} <= set(goals):
                continue
            day = odds_api.parse_time(e["commence_time"]).astimezone(config.LONDON).date().isoformat()
            if (league, day, home, away) not in done:
                done.add((league, day, home, away))
                saved.append([league, day, home, away, int(goals[e["home_team"]]), int(goals[e["away_team"]])])
                count += 1
    if count:
        text = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in sorted(saved, key=lambda r: r[1])) + "\n]\n"
        config.SCORES_PATH.write_text(text, encoding="utf-8")
    return count, errors, remaining
