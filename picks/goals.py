"""Dodatkowe typy na gole: linie 0.5-5.5, obie strzelą, podwójna szansa.

Rozkład wyników jest dopasowany do prawdopodobieństw modelu końcowego (1, X, 2, powyżej 2.5),
więc wszystkie typy w meczu są ze sobą zgodne. Nie pobieramy na nie kursów, żeby nie zużywać kredytów.
"""
import numpy as np
from scipy.optimize import least_squares

from . import config, dixon_coles

LINES = (0.5, 1.5, 3.5, 4.5, 5.5)  # linia 2.5 to zwykłe typy o/u z prawdziwym kursem
DOUBLE = ("hd", "da", "ha")         # 1X, X2, 12


def score_grid(p: dict) -> np.ndarray:
    """Szansa na każdy wynik [gole gospodarzy, gole gości]."""
    total = np.add.outer(np.arange(dixon_coles.MAX_GOALS + 1), np.arange(dixon_coles.MAX_GOALS + 1))

    def miss(x):
        g = dixon_coles.grid(np.exp(x[0]), np.exp(x[1]), x[2])
        return [np.tril(g, -1).sum() - p["h"], np.triu(g, 1).sum() - p["a"], g[total > 2.5].sum() - p["o"]]

    x = least_squares(miss, [.35, .15, -.05], bounds=([-3, -3, -.3], [2, 2, .2]), xtol=1e-6, ftol=1e-8).x
    return dixon_coles.grid(np.exp(x[0]), np.exp(x[1]), x[2])


def compact(g: np.ndarray) -> dict:
    """Rozkład do wyceny typów łączonych: po jednym wyniku na każdy układ (kto wygrał, obie strzeliły, suma goli do 6)."""
    seen, out = {}, {}
    for i, j in sorted(np.ndindex(g.shape), key=lambda x: (sum(x), x)):
        score = seen.setdefault((np.sign(i - j), i > 0 and j > 0, min(i + j, 6)), f"{i}:{j}")
        out[score] = out.get(score, 0) + float(g[i, j])
    return {k: round(v, 6) for k, v in out.items()}


def probabilities(p: dict, g: np.ndarray) -> dict:
    total = np.add.outer(np.arange(len(g)), np.arange(len(g)))
    out = {"hd": p["h"] + p["d"], "da": p["d"] + p["a"], "ha": p["h"] + p["a"]}
    for line in LINES:
        over = float(g[total > line].sum())
        out[f"o{line * 10:02.0f}"], out[f"u{line * 10:02.0f}"] = over, 1 - over
    both = float(g[1:, 1:].sum())
    return out | {"by": both, "bn": 1 - both}


def extend(match: dict) -> dict:
    """Dokłada do meczu szanse, kursy i źródła dodatkowych typów."""
    grid = score_grid(match["probs"])
    probs, price = probabilities(match["probs"], grid), match["price"]
    odds = {s: 1 / (p * (1 + config.MODEL_MARGIN)) for s, p in probs.items()}
    # podwójna szansa z prawdziwych kursów 1X2: tyle daje podzielenie stawki na dwa typy
    odds |= {s: 1 / (1 / price[s[0]] + 1 / price[s[1]]) for s in DOUBLE}
    keep = [s for s in odds if config.MIN_EXTRA_ODDS <= odds[s] <= config.MAX_EXTRA_ODDS]
    return match | {"probs": match["probs"] | {s: float(probs[s]) for s in keep}, "price": price | {s: round(float(odds[s]), 2) for s in keep},
                    "source": match["source"] | {s: "z kursów 1X2" if s in DOUBLE else "kurs modelu" for s in keep},
                    "grid": compact(grid)}
