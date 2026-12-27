"""Cechy meczu nie mogą zależeć od niczego, co stało się w dniu meczu lub później."""
import numpy as np
import pandas as pd

from conftest import synthetic
from picks import config, features, stats
from picks.model import Models

COLS = ["elo_diff", "form_pts", "form_gd", "form_sot", "goals_sum", "sot_sum", "rest_diff", "dc_h", "dc_d", "dc_a", "dc_o"]


def test_przyszlosc_nie_zmienia_cech():
    df = synthetic(seasons=(2024, 2025))
    full = features.build(df, parallel=False)
    for day in sorted(df.date.unique())[25::12]:
        cut = df[df.date <= day].copy()
        cut.loc[cut.date == day, ["hg", "ag", "hst", "ast"]] = np.nan  # wyniki dnia nieznane
        part = features.build(cut, parallel=False)
        today = cut.index[cut.date == day]
        pd.testing.assert_frame_equal(full.loc[today, COLS], part.loc[today, COLS])


def test_statystyki_widza_tylko_przeszlosc():
    df = features.add_market(synthetic(seasons=(2024, 2025)))
    full, cols = stats.add_rates(df), [f"{k}_{x}" for k in stats.COLUMNS for x in ("mean", "rate")]
    day = sorted(df.date.unique())[-5]
    cut = df[df.date <= day].copy()
    cut.loc[cut.date == day, ["hg", "ag", "kh", "ka", "rh", "ra", "fh", "fa"]] = np.nan
    today = cut.index[cut.date == day]
    assert full.loc[today, cols].notna().all().all()
    pd.testing.assert_frame_equal(full.loc[today, cols], stats.add_rates(cut).loc[today, cols])
    other = df.copy()
    other.loc[other.date < day, "kh"] += 3                                   # kontrola: przeszłość ma znaczenie
    assert not np.allclose(full.loc[today, "k_mean"], stats.add_rates(other).loc[today, "k_mean"])


def test_test_wykrywa_przeszlosc():
    """Kontrola: zmiana WCZEŚNIEJSZEGO wyniku musi zmieniać cechy, inaczej test wyżej nic nie sprawdza."""
    df = synthetic(seasons=(2024, 2025))
    other = df.copy()
    other.loc[other.date < other.date.max() - pd.Timedelta(days=14), "hg"] += 2
    a, b = (features.build(x, parallel=False)[COLS] for x in (df, other))
    assert not np.allclose(a.iloc[-1], b.iloc[-1])


def test_modele_ucza_sie_tylko_na_przeszlosci(monkeypatch):
    monkeypatch.setattr(config, "FIRST_TRAIN_SEASON", 2023)
    feats = features.build(synthetic(teams=10), parallel=False)
    test = feats[feats.season == 2026]
    before = Models(feats, 2026)
    assert before.train_max_date < before.cal_max_date < test.date.min()
    changed = feats.copy()
    changed.loc[changed.season == 2026, ["hg", "ag"]] = 9.0
    pd.testing.assert_frame_equal(before.predict(test), Models(changed, 2026).predict(test))
    p = before.predict(test)
    assert np.allclose(p[["p_h", "p_d", "p_a"]].sum(axis=1), 1) and np.allclose(p.p_o + p.p_u, 1)


def test_poniedzialkowa_nauka_widzi_tylko_wczesniejsze_tygodnie(monkeypatch):
    monkeypatch.setattr(config, "FIRST_TRAIN_SEASON", 2023)
    feats = features.build(synthetic(teams=10), parallel=False)
    season = feats[feats.season == 2026]
    day = season.date.sort_values().iloc[len(season) // 2]
    start = day - pd.Timedelta(days=day.weekday())
    week = season[(season.date >= start) & (season.date < start + pd.Timedelta(days=7))]

    def predict(changed_rows, when=day):
        data = feats.copy()
        data.loc[changed_rows, ["hg", "ag"]] = [5.0, 0.0]
        models = Models(data, 2026)
        return models.learn(when), models.predict(week)
    count, base = predict([])
    assert count == (season.date < start).sum() > 0
    pd.testing.assert_frame_equal(base, predict(season.index[season.date >= start])[1])            # ten tydzień i później: bez wpływu
    assert not np.allclose(base, predict(season.index[season.date < start])[1])                    # wcześniejsze tygodnie: wpływ
    pd.testing.assert_frame_equal(base, predict([], start)[1])                                     # cały tydzień te same wagi
    frozen = Models(feats, 2026)
    assert frozen.learn(season.date.min()) == 0 and not np.allclose(base, frozen.predict(week))    # początek sezonu: jak dotąd


def test_kursy_zamkniecia_nie_sa_uzywane():
    from picks.history import ODDS
    used = [c for pair in ODDS.values() for c in pair]
    assert not any(c.startswith("AvgC") or "BbAvC" in c for c in used)
