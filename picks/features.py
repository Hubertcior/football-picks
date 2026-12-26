"""Cechy znane PRZED meczem: Elo, forma, Dixon-Coles i kursy przedmeczowe.

Zasada: mecz z dnia D widzi tylko mecze z dni wcześniejszych niż D.
Dixon-Coles jest liczony raz w tygodniu, na meczach sprzed poniedziałku.
"""
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from . import dixon_coles

ELO_K, ELO_HOME, ELO_START, ELO_PROMOTED = 20.0, 60.0, 1500.0, 1400.0
FORM = 5
DEFAULT = (1.3, 1.35, 1.35, 4.3, 4.3)  # punkty, gole +/-, strzały celne +/- dla drużyny bez historii


def _form(games) -> np.ndarray:
    rows = np.array(list(games) + [DEFAULT] * (FORM - len(games)), float)
    return np.where(np.isnan(rows), DEFAULT, rows).mean(axis=0)


def _league_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["date", "home"])
    first_season = df["season"].min()
    elo, games, last = {}, defaultdict(lambda: deque(maxlen=FORM)), {}
    played = df[df["hg"].notna()]
    dates = played["date"].to_numpy()
    p_home, p_away = played["home"].to_numpy(str), played["away"].to_numpy(str)
    p_hg, p_ag = played["hg"].to_numpy(float), played["ag"].to_numpy(float)
    fits, out = {}, {}

    for day, block in df.groupby("date", sort=True):
        monday = day - pd.Timedelta(days=day.weekday())
        if monday not in fits:
            mask = (dates < np.datetime64(monday)) & (
                dates >= np.datetime64(monday - pd.Timedelta(days=dixon_coles.WINDOW_DAYS)))
            age = (np.datetime64(monday) - dates[mask]) / np.timedelta64(1, "D")
            fits[monday] = dixon_coles.fit(p_home[mask], p_away[mask], p_hg[mask], p_ag[mask], age) \
                if mask.sum() >= 50 else None
        model = fits[monday]

        # 1) najpierw cechy dla wszystkich meczów dnia...
        for r in block.itertuples():
            for t in (r.home, r.away):
                elo.setdefault(t, ELO_START if r.season == first_season else ELO_PROMOTED)
            fh, fa = _form(games[r.home]), _form(games[r.away])
            rest = [min((day - last[t]).days, 14) if t in last else 14 for t in (r.home, r.away)]
            dc = model.probs(r.home, r.away) if model else (np.nan,) * 4
            out[r.Index] = (elo[r.home] - elo[r.away], fh[0] - fa[0],
                            (fh[1] - fh[2]) - (fa[1] - fa[2]), (fh[3] - fh[4]) - (fa[3] - fa[4]),
                            fh[1] + fh[2] + fa[1] + fa[2], fh[3] + fh[4] + fa[3] + fa[4],
                            rest[0] - rest[1], *dc)
        # 2) ...a dopiero potem aktualizacja o ich wyniki
        for r in block.itertuples():
            if np.isnan(r.hg):
                continue
            expected = 1 / (1 + 10 ** (-(elo[r.home] - elo[r.away] + ELO_HOME) / 400))
            score = 1.0 if r.hg > r.ag else 0.5 if r.hg == r.ag else 0.0
            delta = ELO_K * np.log2(abs(r.hg - r.ag) + 1 if r.hg != r.ag else 2) * (score - expected)
            elo[r.home] += delta
            elo[r.away] -= delta
            games[r.home].append((3 * (score == 1) + (score == .5), r.hg, r.ag, r.hst, r.ast))
            games[r.away].append((3 * (score == 0) + (score == .5), r.ag, r.hg, r.ast, r.hst))
            last[r.home] = last[r.away] = day
    cols = ["elo_diff", "form_pts", "form_gd", "form_sot", "goals_sum", "sot_sum", "rest_diff",
            "dc_h", "dc_d", "dc_a", "dc_o"]
    return pd.DataFrame.from_dict(out, orient="index", columns=cols)


def add_market(df: pd.DataFrame) -> pd.DataFrame:
    """Prawdopodobieństwa z kursów po proporcjonalnym usunięciu marży."""
    df = df.copy()
    for keys in ("hda", "ou"):
        inv = 1 / df[[f"odds_{k}" for k in keys]]
        total = inv.sum(axis=1, skipna=False)
        for k in keys:
            df[f"mk_{k}"] = inv[f"odds_{k}"] / total
    return df


def build(df: pd.DataFrame, parallel: bool = True) -> pd.DataFrame:
    """Dokleja cechy. Mecze przyszłe mają hg/ag = NaN i przechodzą przez ten sam kod."""
    groups = [g for _, g in df.groupby("league")]
    if parallel:
        with ProcessPoolExecutor(min(len(groups), 5)) as pool:
            parts = list(pool.map(_league_features, groups))
    else:
        parts = [_league_features(g) for g in groups]
    return add_market(df.join(pd.concat(parts)))
