"""Kartki, rzuty rożne i faule w meczu: oczekiwana liczba i szanse dla przesuwanej linii.

Każda drużyna ma cztery liczby na statystykę: ile jej przypada i ile przypada rywalom, w stosunku do średniej ligi,
z większą wagą nowszych meczów. Regresja Poissona łączy je ze średnią ligi i tym, jak wyrównany jest mecz.
Zasada ta sama co w features.py: mecz z dnia D widzi tylko mecze z dni wcześniejszych.
"""
from collections import defaultdict, deque

import numpy as np
import pandas as pd
from scipy.stats import nbinom, poisson
from sklearn.linear_model import PoissonRegressor

from . import config

# litera -> (kolumny gospodarzy, kolumny gości) w football-data
COLUMNS = {"k": (("HY", "HR"), ("AY", "AR")), "r": (("HC",), ("AC",)), "f": (("HF",), ("AF",))}
LINES = {"k": (1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5), "r": (6.5, 7.5, 8.5, 9.5, 10.5, 11.5, 12.5),
         "f": (17.5, 19.5, 21.5, 23.5, 25.5, 27.5, 29.5)}
DECAY, PRIOR = 0.97, 15        # dobrane na sezonach 2017-2022, potwierdzone na 2023-2025
LEAGUE_GAMES, MIN_GAMES, MIN_TRAIN = 400, 60, 1000


def is_stat(sel: str) -> bool:
    return sel[0] in COLUMNS and sel[1:2] in ("o", "u") and sel[2:].isdigit()


def totals(row) -> dict | None:
    """Liczby z meczu albo None, gdy football-data jeszcze ich nie podało (szybkie wyniki mają same gole)."""
    values = {k: getattr(row, f"{k}h", np.nan) + getattr(row, f"{k}a", np.nan) for k in COLUMNS}
    return None if any(np.isnan(v) for v in values.values()) else {k: int(v) for k, v in values.items()}


def _league_rates(df: pd.DataFrame) -> pd.DataFrame:
    df, out = df.sort_values(["date", "home"]), {}
    for k in COLUMNS:
        teams, recent = defaultdict(lambda: (0.0, 0.0, 0.0)), deque(maxlen=LEAGUE_GAMES)
        rows = df[["date", "home", "away", f"{k}h", f"{k}a"]].set_axis(["date", "home", "away", "x", "y"], axis=1)
        for _, day in rows.groupby("date", sort=True):
            mean = np.mean(recent) if len(recent) >= MIN_GAMES else np.nan
            for r in day.itertuples():
                rate = [(v + PRIOR) / (w + PRIOR) for w, *both in (teams[r.home], teams[r.away]) for v in both]
                out.setdefault(r.Index, {}).update({f"{k}_mean": mean, f"{k}_rate": sum(rate) / 4})
            for r in day.itertuples():
                if np.isnan(r.x) or np.isnan(r.y):
                    continue
                recent.append(r.x + r.y)
                half = (r.x + r.y if np.isnan(mean) else mean) / 2 or 1
                for team, own, other in ((r.home, r.x, r.y), (r.away, r.y, r.x)):
                    w, a, b = teams[team]
                    teams[team] = (w * DECAY + 1, a * DECAY + own / half, b * DECAY + other / half)
    return pd.DataFrame.from_dict(out, orient="index")


def add_rates(feats: pd.DataFrame) -> pd.DataFrame:
    return feats.join(pd.concat([_league_rates(g) for _, g in feats.groupby("league")]))


def _inputs(d: pd.DataFrame, k: str) -> np.ndarray:
    return np.column_stack([np.log(d[f"{k}_mean"]), np.log(d[f"{k}_rate"]), (d.mk_h - d.mk_a).abs(), d.mk_o - .5])


def _over(line: float, mu, spread: float):
    n = int(line)
    return 1 - (poisson.cdf(n, mu) if spread < 1e-4 else nbinom.cdf(n, 1 / spread, 1 / (1 + spread * mu)))


def probabilities(rated: pd.DataFrame, season: int, todo: pd.DataFrame) -> pd.DataFrame:
    """Szanse dla meczów todo. Model uczy się tylko na sezonach wcześniejszych niż season."""
    out = pd.DataFrame(index=todo.index)
    for k in COLUMNS:
        ready = rated[[f"{k}_mean", "mk_h", "mk_o"]].notna().all(axis=1)
        train = rated[ready & rated[f"{k}h"].notna() & rated[f"{k}a"].notna() & (rated.season < season) & (rated.season > config.FIRST_TRAIN_SEASON)]
        new = todo[ready.reindex(todo.index)]
        if len(train) < MIN_TRAIN or new.empty:
            continue
        y = train[f"{k}h"] + train[f"{k}a"]
        model = PoissonRegressor(alpha=1e-4, max_iter=500).fit(_inputs(train, k), y)
        fitted = model.predict(_inputs(train, k))
        spread = max(0.0, float((((y - fitted) ** 2 - fitted) / fitted ** 2).mean()))  # o ile rozrzut przekracza Poissona
        mu = model.predict(_inputs(new, k))
        for line in LINES[k]:
            over = pd.Series(_over(line, mu, spread), index=new.index)
            out[f"{k}o{line * 10:.0f}"], out[f"{k}u{line * 10:.0f}"] = over, 1 - over
    return out


def extend(match: dict, probs: dict) -> dict:
    """Dokłada do meczu typy na statystyki z kursem modelu."""
    odds = {s: round(1 / (p * (1 + config.MODEL_MARGIN)), 2) for s, p in probs.items() if p > 0}
    keep = [s for s in odds if config.MIN_EXTRA_ODDS <= odds[s] <= config.MAX_EXTRA_ODDS]
    return match | {"probs": match["probs"] | {s: float(probs[s]) for s in keep}, "price": match["price"] | {s: odds[s] for s in keep},
                    "source": match["source"] | {s: "kurs modelu" for s in keep}}
