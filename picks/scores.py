"""Szybkie wyniki do rozliczania wieczorem i w nocy, z kilku źródeł po kolei (sources.py).

Służą tylko do rozliczeń. Model uczy się wyłącznie na football-data.co.uk, a gdy tam pojawi się
wynik tego samego meczu, to on ma pierwszeństwo.
"""
import calendar
import json
from datetime import datetime, timedelta

import pandas as pd

from . import config, odds_api, sources
from .teams import map_team

FIELDS = ["league", "date", "home", "away", "hg", "ag"]
PAID_EVERY = timedelta(minutes=55)  # budzik dzwoni co 20 minut z małym poślizgiem, więc trochę mniej niż godzina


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


def _started(now: datetime, minutes: int = 0) -> list[dict]:
    """Mecze z oferty i z listy oczekujących, które zaczęły się co najmniej tyle minut temu i nie mają szybkiego wyniku."""
    offers = config.WEB_DATA / "offers.json"
    matches = json.loads(offers.read_text(encoding="utf-8"))["matches"] if offers.exists() else []
    if config.WAITING_PATH.exists():
        matches += json.loads(config.WAITING_PATH.read_text(encoding="utf-8"))
    saved = {tuple(r[:4]) for r in _saved()}
    fields = ("league", "date", "home", "away")
    found = {tuple(m[k] for k in fields): {k: m[k] for k in (*fields, "kickoff")} for m in matches
             if odds_api.parse_time(m["kickoff"]) + timedelta(minutes=minutes) <= now}
    return [m for key, m in found.items() if key not in saved]


def due(now: datetime) -> list[dict]:
    """Mecze, które powinny już być skończone, a czekają na wynik."""
    return _started(now, config.MATCH_MINUTES)


def remember(now: datetime) -> None:
    """Przed nadpisaniem oferty: rozpoczęte mecze bez wyniku znikną z niej, więc zapisujemy je osobno.

    Po 3 dniach źródła już ich nie pokazują; wtedy wynik przychodzi z football-data.co.uk.
    """
    rows = [m for m in _started(now) if odds_api.parse_time(m["kickoff"]) > now - timedelta(days=3)]
    config.WAITING_PATH.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _spare(left: int | None, now: datetime) -> bool:
    """Czy stać nas na wyniki z The Odds API, nie ruszając kredytów na poranne kursy do końca miesiąca."""
    today = now.astimezone(config.WARSAW).date()
    mornings = calendar.monthrange(today.year, today.month)[1] - today.day + 1
    return left is None or left - 2 >= mornings * 2 * len(config.LEAGUES)


def _credits() -> int | None:
    path = config.WEB_DATA / "data.json"
    return json.loads(path.read_text(encoding="utf-8")).get("credits_left") if path.exists() else None


def _save_credits(left: int) -> None:
    """Od razu po zapytaniu, także gdy nie dało wyniku: następny przebieg ma liczyć od prawdziwego stanu."""
    path = config.WEB_DATA / "data.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8")) | {"credits_left": left}
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def paid_at() -> datetime | None:
    """Kiedy ostatnio pytaliśmy płatne źródło."""
    return datetime.fromisoformat(json.loads(config.PAID_PATH.read_text(encoding="utf-8"))) if config.PAID_PATH.exists() else None


def _unmapped(names: set[str], now: datetime) -> None:
    """Nieznane nazwy zapisujemy raz, żeby dopisać je do teams.py. Nigdy nie zgadujemy."""
    known = config.UNMAPPED_PATH.read_text(encoding="utf-8") if config.UNMAPPED_PATH.exists() else ""
    new = sorted(n for n in names if n not in known)
    if new:
        print(f"UWAGA: nieznane drużyny w wynikach: {', '.join(new)}")
        with config.UNMAPPED_PATH.open("a", encoding="utf-8") as f:
            f.writelines(f"{now.astimezone(config.WARSAW).date()} {n}\n" for n in new)


def fetch(hist: pd.DataFrame, now: datetime, hourly: bool = False) -> tuple[int, list[str], int | None]:
    """Dopisuje wyniki skończonych meczów. Pyta źródła po kolei, aż nic nie czeka.

    Błąd albo wyczerpany limit oznacza przejście do następnego źródła. W porze meczów po płatne sięgamy tylko
    dla lig, w których nie odpowiedziało żadne darmowe, i najwyżej raz na godzinę; w nocy także wtedy, gdy
    darmowe nie ma jeszcze wyniku.
    """
    current = with_scores(hist)
    done = {(r.league, r.date.date().isoformat(), r.home, r.away) for r in current[current.hg.notna()].itertuples()}
    matches = due(now)
    saved, count, remaining, left = _saved(), 0, None, _credits()
    answered, problems, unknown = set(), {}, set()
    for name, ask, covers, together, paid in sources.SOURCES:
        leagues = sorted({m["league"] for m in matches if (m["league"], m["date"], m["home"], m["away"]) not in done} & covers)
        if paid and hourly:
            leagues = [lg for lg in leagues if lg not in answered]
            if leagues and (last := paid_at()) and now - last < PAID_EVERY:
                print(f"{name}: pytaliśmy niecałą godzinę temu, czekamy.")
                continue
        for group in [leagues] if together and leagues else [[lg] for lg in leagues]:
            try:
                if paid and not _spare(left, now):
                    raise sources.SourceError("kredyty zostają na poranne kursy")
                if paid:  # przed zapytaniem, bo nieudane też mogło kosztować
                    config.PAID_PATH.write_text(json.dumps(now.isoformat()) + "\n", encoding="utf-8")
                found, credits = ask(group, now)
            except sources.SourceError as e:
                print(f"{name}: {e}, liga: {', '.join(group)}")
                for lg in group:
                    problems.setdefault(lg, []).append(f"{name}: {e}")
                continue
            answered |= set(group)
            if credits is not None:
                remaining = left = credits
                _save_credits(credits)
            for league, kickoff, home_raw, away_raw, hg, ag in found:
                h = hist[hist.league == league]
                known = set(h.home) | set(h.away)
                home, away = (map_team(league, x, known) for x in (home_raw, away_raw))
                unknown |= {f"{league}: {raw}" for raw, ours in ((home_raw, home), (away_raw, away)) if not ours}
                day = kickoff.astimezone(config.LONDON).date().isoformat()
                if home and away and (league, day, home, away) not in done:
                    done.add((league, day, home, away))
                    saved.append([league, day, home, away, int(hg), int(ag)])
                    count += 1
    _unmapped(unknown, now)
    if count:
        text = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in sorted(saved, key=lambda r: r[1])) + "\n]\n"
        config.SCORES_PATH.write_text(text, encoding="utf-8")
    return count, [f"{lg}: {'; '.join(p)}" for lg, p in problems.items() if lg not in answered], remaining
