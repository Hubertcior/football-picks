"""Codzienny przebieg: rozlicz, pobierz kursy, wytypuj, zapisz, wyeksportuj."""
from datetime import datetime, timezone

import pandas as pd

from . import config, features, goals, history, odds_api, odds_log, report, scores, stats, store
from .model import Models, usable
from .selection import best_pick, make_coupons
from .settle import settle
from .teams import map_team


def to_fixtures(odds: dict, hist: pd.DataFrame, now: datetime) -> tuple[list[dict], list[str]]:
    """Mecze z kursów z nazwami drużyn jak w historii oraz lista niedopasowanych."""
    season = config.season_of(now.astimezone(config.WARSAW).date())
    rows, missing = [], []
    for league, events in odds["leagues"].items():
        h = hist[hist.league == league]
        known = set(h.home) | set(h.away)
        for e in events:
            kickoff = odds_api.parse_time(e["kickoff"])
            if not odds_api.in_window(kickoff, now, config.OFFER_HOURS):
                continue
            home, away = (map_team(league, e[k], known) for k in ("home", "away"))
            missing += [f"{league}: {e[k]}" for k, v in (("home", home), ("away", away)) if v is None]
            if home and away:
                rows.append({"league": league, "season": season, "home": home, "away": away,
                             "date": pd.Timestamp(kickoff.astimezone(config.LONDON).date()),
                             "kickoff": kickoff.astimezone(timezone.utc).isoformat(),
                             "price": e["price"], "source": e["source"],
                             **{f"odds_{s}": e["average"].get(s) for s in "hdaou"}})
    return rows, missing


def analyse(hist: pd.DataFrame, fixtures: list[dict], now: datetime) -> list[dict]:
    """Prawdopodobieństwa modelu i rynku dla każdego meczu z kompletem kursów."""
    if not fixtures:
        return []
    data = pd.concat([hist, pd.DataFrame(fixtures)], ignore_index=True)
    data[[f"odds_{s}" for s in "hdaou"]] = data[[f"odds_{s}" for s in "hdaou"]].astype(float)
    feats = features.build(data)
    todo = feats[feats.kickoff.notna() & usable(feats)]
    if todo.empty:
        return []
    season = int(todo.season.iloc[0])
    models = Models(feats[feats.kickoff.isna()], season)
    learned = models.learn(pd.Timestamp(now.astimezone(config.WARSAW).date()))
    print(f"Model uczył się także na {learned} meczach tego sezonu, sprzed ostatniego poniedziałku.")
    probs = models.predict(todo)
    extra = stats.probabilities(rated := stats.add_rates(feats), season, rated.loc[todo.index])
    return [{"league": r.league, "home": r.home, "away": r.away, "kickoff": r.kickoff,
             "match_date": r.date.date().isoformat(), "price": r["price"], "source": r["source"],
             "probs": {s: float(probs.at[i, f"p_{s}"]) for s in "hdaou"},
             "stats": extra.loc[i].dropna().to_dict(),
             "market": {s: float(r[f"mk_{s}"]) for s in "hdaou"}} for i, r in todo.iterrows()]


def auto_picks(matches: list[dict], now: datetime) -> list[dict]:
    """Typy modelu: tylko najbliższa doba i tylko mecze spełniające zasady."""
    picks = []
    for m in matches:
        best = best_pick(m["probs"], m["price"])
        if best and odds_api.in_window(odds_api.parse_time(m["kickoff"]), now):
            picks.append(best | {k: m[k] for k in ("league", "home", "away", "kickoff", "match_date")}
                         | {"source": m["source"][best["sel"]], "market_prob": m["market"][best["sel"]]})
    return picks


def night(now: datetime | None = None) -> int:
    """Nocny przebieg: tylko wyniki i rozliczenia. Kursy i typy zostają na rano."""
    now = now or datetime.now(timezone.utc)
    odds_api.load_env()
    history.download(now.astimezone(config.WARSAW).date())
    hist = history.load()
    errors = settle_scores(hist, now, *scores.fetch(hist, now))
    return 1 if errors else 0


def live(now: datetime | None = None) -> bool:
    """Częsty przebieg w porze meczów. Bez skończonych meczów nie wysyła żadnego zapytania. Mówi, czy jest co zapisać."""
    now = now or datetime.now(timezone.utc)
    if not scores.due(now):
        print("Żaden mecz nie czeka na wynik.")
        return False
    odds_api.load_env()
    if not any(config.HISTORY_DIR.glob("*.csv")):  # zwykle jest z porannego przebiegu
        history.download(now.astimezone(config.WARSAW).date())
    hist = history.load()
    new, errors, remaining = scores.fetch(hist, now, hourly=True)
    if not new:
        print("Nie ma jeszcze nowych wyników.")
        return scores.paid_at() == now  # po płatnym zapytaniu zapisujemy jego godzinę i stan kredytów
    settle_scores(hist, now, new, errors, remaining)
    return True


def settle_scores(hist, now: datetime, new: int, errors: list[str], remaining: int | None) -> list[str]:
    """Rozlicza kupony modelu i odświeża pliki strony."""
    results = scores.with_scores(hist)
    db = store.connect()
    print(f"Nowych wyników: {new}, rozliczono kuponów: {settle(db, results, now)}")
    warnings = [f"Nie pobrano wyników: {e}" for e in errors]
    report.export_night(db, now, remaining, warnings)
    report.export_results(results, now)
    db.close()
    if remaining is not None:
        print(f"Pozostało kredytów API: {remaining}")
    for w in warnings:
        print(f"UWAGA: {w}")
    return errors


def run(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(config.WARSAW).date()
    odds_api.load_env()
    scores.remember(now)
    warnings = []

    fresh = history.download(today)
    hist = history.load()
    db = store.connect()
    print(f"Rozliczono kuponów: {settle(db, scores.with_scores(hist), now)}")

    odds = odds_api.fetch(now)
    warnings += [f"Nie pobrano kursów: {e}" for e in odds["errors"]]
    # bez świeżych wyników forma i Elo byłyby nieaktualne, więc takiej ligi nie typujemy
    stale = [lg for lg, ev in odds["leagues"].items() if ev and lg not in fresh]
    warnings += [f"Pominięto {lg}: brak świeżych wyników bieżącego sezonu" for lg in stale]
    odds["leagues"] = {lg: ev for lg, ev in odds["leagues"].items() if lg not in stale}

    fixtures, missing = to_fixtures(odds, hist, now)
    if missing:
        warnings += [f"Niedopasowana drużyna: {m}" for m in missing]
        with config.UNMAPPED_PATH.open("a", encoding="utf-8") as f:
            f.writelines(f"{today} {m}\n" for m in missing)

    print(f"Zapisano kursy meczów: {odds_log.append(fixtures, today.isoformat())}")

    matches = [stats.extend(goals.extend(m), m["stats"]) for m in analyse(hist, fixtures, now)]
    today_count = sum(odds_api.in_window(odds_api.parse_time(f["kickoff"]), now) for f in fixtures)
    if store.has_coupons(db, today.isoformat()):
        print("Kupony na dziś już istnieją; nic nie dopisuję.")
    elif today_count:
        used = store.used_matches(db)
        picks = [p for p in auto_picks(matches, now)
                 if (p["league"], p["home"], p["away"], p["match_date"]) not in used]
        coupons = make_coupons(picks)
        store.save(db, coupons, now.isoformat(timespec="seconds"), today.isoformat())
        print(f"Meczów: {today_count}, typów z przewagą: {len(picks)}, kuponów: {len(coupons)}")
    else:
        print("Brak meczów w najbliższej dobie.")

    report.export(db, now, today_count, odds["remaining"], warnings)
    report.export_offers(matches, len(fixtures) - len(matches), odds["fetched_at"])
    print(f"Typów w kuponie AI na dziś: {len(report.export_daily(matches, now))}")
    report.export_results(scores.with_scores(hist), now)
    print(f"Oferta na 7 dni: {len(matches)} meczów")
    db.close()
    print(f"Pozostało kredytów API: {odds['remaining']}")
    for w in warnings:
        print(f"UWAGA: {w}")
    # kod 1 = automat pokaże błąd na czerwono, ale rozliczenia i strona są już zapisane
    return 1 if odds["errors"] else 0
