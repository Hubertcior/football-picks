"""Model Poissona z poprawką Dixona-Colesa dla niskich wyników."""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.stats import poisson

HALF_LIFE_DAYS = 365.0   # mecz sprzed roku waży połowę
WINDOW_DAYS = 3 * 365
RIDGE = 3.0              # ściąga siłę drużyn z małą liczbą meczów do średniej
MAX_GOALS = 10


def grid(lam: float, mu: float, rho: float) -> np.ndarray:
    """Szansa na każdy wynik do 10 goli na drużynę."""
    k = np.arange(MAX_GOALS + 1)
    g = np.outer(poisson.pmf(k, lam), poisson.pmf(k, mu))
    g[0, 0] *= 1 - lam * mu * rho
    g[0, 1] *= 1 + lam * rho
    g[1, 0] *= 1 + mu * rho
    g[1, 1] *= 1 - rho
    return g / g.sum()


@dataclass
class Fit:
    mu: float
    home: float
    attack: dict
    defence: dict
    rho: float

    def rates(self, home: str, away: str) -> tuple[float, float]:
        a, d = self.attack, self.defence
        return (float(np.exp(self.mu + self.home + a.get(home, 0) - d.get(away, 0))),
                float(np.exp(self.mu + a.get(away, 0) - d.get(home, 0))))

    def probs(self, home: str, away: str) -> tuple[float, float, float, float]:
        """P(1), P(X), P(2), P(powyżej 2.5)."""
        lam, mu = self.rates(home, away)
        g = grid(lam, mu, self.rho)
        over = g[np.add.outer(np.arange(len(g)), np.arange(len(g))) > 2.5].sum()
        return np.tril(g, -1).sum(), np.trace(g), np.triu(g, 1).sum(), over


def fit(home, away, hg, ag, age_days) -> Fit:
    """Ważona największa wiarygodność; siły drużyn liczone z gradientem analitycznym."""
    teams, idx = np.unique(np.concatenate([home, away]), return_inverse=True)
    n, m = len(teams), len(home)
    h, a = idx[:m], idx[m:]
    w = 0.5 ** (np.asarray(age_days, float) / HALF_LIFE_DAYS)

    def loss(p):
        mu, adv, att, dfn = p[0], p[1], p[2:2 + n], p[2 + n:]
        lh, la = mu + adv + att[h] - dfn[a], mu + att[a] - dfn[h]
        eh, ea = np.exp(lh), np.exp(la)
        rh, ra = w * (eh - hg), w * (ea - ag)
        value = np.sum(w * (eh - hg * lh + ea - ag * la)) + RIDGE / 2 * np.sum(p[2:] ** 2)
        g_att = np.bincount(h, rh, n) + np.bincount(a, ra, n) + RIDGE * att
        g_def = -np.bincount(a, rh, n) - np.bincount(h, ra, n) + RIDGE * dfn
        return value, np.concatenate([[rh.sum() + ra.sum(), rh.sum()], g_att, g_def])

    start = np.zeros(2 + 2 * n)
    start[:2] = 0.2, 0.2
    p = minimize(loss, start, jac=True, method="L-BFGS-B").x
    att, dfn = p[2:2 + n], p[2 + n:]
    lam, mu = np.exp(p[0] + p[1] + att[h] - dfn[a]), np.exp(p[0] + att[a] - dfn[h])

    def rho_loss(rho):
        tau = np.ones(m)
        for x, y, t in ((0, 0, 1 - lam * mu * rho), (0, 1, 1 + lam * rho),
                        (1, 0, 1 + mu * rho), (1, 1, np.full(m, 1 - rho))):
            tau = np.where((hg == x) & (ag == y), t, tau)
        return -np.sum(w * np.log(np.clip(tau, 1e-6, None)))

    rho = minimize_scalar(rho_loss, bounds=(-0.2, 0.1), method="bounded").x
    return Fit(p[0], p[1], dict(zip(teams, att)), dict(zip(teams, dfn)), float(rho))
