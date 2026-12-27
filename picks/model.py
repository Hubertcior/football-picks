"""Modele prawdopodobieństw. Każdy wariant zwraca kolumny p_h, p_d, p_a, p_o, p_u."""
import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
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


def monday(day):
    """Początek tygodnia: od tego dnia działają wagi wyuczone na wszystkich wcześniejszych meczach."""
    return day - pd.to_timedelta(day.weekday() if isinstance(day, pd.Timestamp) else day.dt.weekday, unit="D")


def _fit(x, y):
    return make_pipeline(StandardScaler(), LogisticRegression(alpha=10.0, max_iter=1000)).fit(x, y)


def _sharpen(p, power):
    q = np.clip(p, EPS, 1) ** power
    return q / q.sum(axis=1, keepdims=True)


class Calibrated:
    """Kalibracja temperaturą na sezonie, którego model nie widział. Potem model uczy się na całości."""

    def __init__(self, x, y, x_cal, y_cal):
        seen, rows = _fit(x, y).predict_proba(x_cal), np.arange(len(y_cal))
        self.power = minimize_scalar(lambda t: -_log(_sharpen(seen, t)[rows, y_cal]).mean(), bounds=(.5, 2), method="bounded").x
        self.x, self.y = np.vstack([x, x_cal]), np.concatenate([y, y_cal])
        self.model = _fit(self.x, self.y)

    def learn(self, x, y):
        """Uczy się od nowa: wcześniejsze sezony i podane mecze bieżącego. Kalibracja zostaje."""
        self.model = _fit(np.vstack([self.x, x]), np.concatenate([self.y, y]))

    def predict_proba(self, x):
        return _sharpen(self.model.predict_proba(x), self.power)


class Models:
    """Użycie w sezonie S: kalibracja na S-1 modelem z sezonów < S-1, potem uczenie na wszystkich < S.

    W trakcie sezonu learn() dokłada mecze rozegrane przed poniedziałkiem danego tygodnia.
    """

    def __init__(self, feats: pd.DataFrame, season: int):
        done = feats[feats.hg.notna() & usable(feats) & (feats.season >= config.FIRST_TRAIN_SEASON)]
        train, cal = done[done.season < season - 1], done[done.season == season - 1]
        self.current, self.learned_max_date = done[done.season == season], None
        self.train_max_date, self.cal_max_date = train.date.max(), cal.date.max()
        self.result = Calibrated(_x_result(train), outcome(train), _x_result(cal), outcome(cal))
        self.goals = Calibrated(_x_goals(train), is_over(train), _x_goals(cal), is_over(cal))
        past = done[done.season < season]
        self.elo = LogisticRegression().fit(past[["elo_diff"]].to_numpy() / 400, outcome(past))
        self.over_rate = is_over(past).mean()

    def learn(self, day: pd.Timestamp) -> int:
        """Wagi na tydzień, do którego należy podany dzień. Zwraca liczbę meczów tego sezonu użytych do nauki."""
        new = self.current[self.current.date < monday(day)]
        if len(new):
            self.learned_max_date = new.date.max()
            self.result.learn(_x_result(new), outcome(new))
            self.goals.learn(_x_goals(new), is_over(new))
        return len(new)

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
