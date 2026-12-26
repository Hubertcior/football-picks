"""Modele prawdopodobieństw. Każdy wariant zwraca kolumny p_h, p_d, p_a, p_o, p_u."""
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import config

VARIANTS = {"market": "Baseline (kursy)", "dc": "Dixon-Coles", "elo": "Elo", "final": "Model końcowy"}
P = ["p_h", "p_d", "p_a", "p_o", "p_u"]
EPS = 1e-6


def outcome(df) -> np.ndarray:
    return np.where(df.hg > df.ag, 0, np.where(df.hg == df.ag, 1, 2))


def is_over(df) -> np.ndarray:
    return ((df.hg + df.ag) > 2.5).to_numpy(int)


def _log(x):
    return np.log(np.clip(x, EPS, 1))


def _x_result(df):
    return np.column_stack([
        _log(df.mk_h) - _log(df.mk_d), _log(df.mk_a) - _log(df.mk_d),
        _log(df.dc_h) - _log(df.dc_d), _log(df.dc_a) - _log(df.dc_d),
        df.elo_diff, df.form_pts, df.form_gd, df.form_sot, df.rest_diff])


def _x_goals(df):
    return np.column_stack([
        _log(df.mk_o) - _log(df.mk_u), _log(df.dc_o) - _log(1 - df.dc_o),
        df.goals_sum, df.sot_sum, df.elo_diff.abs()])


def usable(df) -> pd.Series:
    return df[["mk_h", "mk_o", "dc_h", "dc_o"]].notna().all(axis=1)


def _calibrated(x, y, x_cal, y_cal):
    base = make_pipeline(StandardScaler(), LogisticRegression(alpha=10.0, max_iter=1000)).fit(x, y)
    return CalibratedClassifierCV(FrozenEstimator(base), method="temperature").fit(x_cal, y_cal)


class Models:
    """Uczenie na sezonach < S-1, kalibracja na sezonie S-1, użycie w sezonie S."""

    def __init__(self, feats: pd.DataFrame, season: int):
        done = feats[feats.hg.notna() & usable(feats) & (feats.season >= config.FIRST_TRAIN_SEASON)]
        train, cal = done[done.season < season - 1], done[done.season == season - 1]
        self.train_max_date, self.cal_max_date = train.date.max(), cal.date.max()
        self.result = _calibrated(_x_result(train), outcome(train), _x_result(cal), outcome(cal))
        self.goals = _calibrated(_x_goals(train), is_over(train), _x_goals(cal), is_over(cal))
        past = done[done.season < season]
        self.elo = LogisticRegression().fit(past[["elo_diff"]].to_numpy() / 400, outcome(past))
        self.over_rate = is_over(past).mean()

    def predict(self, df: pd.DataFrame, variant: str = "final") -> pd.DataFrame:
        if variant == "market":
            v = df[["mk_h", "mk_d", "mk_a", "mk_o", "mk_u"]].to_numpy()
        elif variant == "dc":
            v = np.column_stack([df.dc_h, df.dc_d, df.dc_a, df.dc_o, 1 - df.dc_o])
        elif variant == "elo":  # Elo nie mówi nic o golach: dla 2.5 bierzemy średnią z historii
            over = np.full(len(df), self.over_rate)
            v = np.column_stack([self.elo.predict_proba(df[["elo_diff"]].to_numpy() / 400), over, 1 - over])
        else:
            over = self.goals.predict_proba(_x_goals(df))[:, 1]
            v = np.column_stack([self.result.predict_proba(_x_result(df)), over, 1 - over])
        return pd.DataFrame(v, index=df.index, columns=P)
