"""Zasady wyboru typów; wspólne dla backtestu i codziennej pracy."""
from . import config

SELECTIONS = {"h": ("1X2", "1 (gospodarze)"), "d": ("1X2", "X (remis)"), "a": ("1X2", "2 (goście)"),
              "o": ("Gole 2.5", "powyżej 2.5"), "u": ("Gole 2.5", "poniżej 2.5")}


def best_pick(probs: dict, odds: dict) -> dict | None:
    """Najlepszy typ w meczu albo None. Jeden typ na mecz, bo typy z meczu są zależne."""
    options = [{"sel": k, "odds": odds[k], "prob": probs[k], "edge": probs[k] * odds[k]}
               for k in SELECTIONS if odds.get(k) and config.MIN_ODDS <= odds[k] <= config.MAX_ODDS]
    options = [o for o in options if o["edge"] > config.MIN_EDGE]
    return max(options, key=lambda o: o["edge"]) if options else None


def suggest(probs: dict, odds: dict) -> str:
    """Typ podpowiadany na stronie: najbardziej prawdopodobny z kursem co najmniej 1.5."""
    options = [s for s in SELECTIONS if odds[s] >= config.SUGGEST_MIN_ODDS] or list(SELECTIONS)
    return max(options, key=lambda s: probs[s])


def make_coupons(picks: list[dict]) -> list[list[dict]]:
    """Do 7 singli i do 3 podwójnych z rozłącznych par najlepszych typów."""
    ranked = sorted(picks, key=lambda p: (-p["edge"], p["home"]))[:config.MAX_SINGLES]
    pairs = [[a, b] for a, b in zip(ranked[::2], ranked[1::2])][:config.MAX_DOUBLES]
    return [[p] for p in ranked] + pairs


def leg_status(sel: str, hg: float, ag: float) -> str:
    won = {"h": hg > ag, "d": hg == ag, "a": hg < ag, "o": hg + ag > 2.5, "u": hg + ag < 2.5}[sel]
    return "won" if won else "lost"


def payout(stake: float, legs: list[tuple[str, float]]) -> tuple[str, float]:
    """Status i wypłata kuponu. Zwrócona noga ma kurs 1. Podatek 10% tylko od wygranej > 2280 zł."""
    statuses = [s for s, _ in legs]
    if "lost" in statuses:
        return "lost", 0.0
    if all(s == "void" for s in statuses):
        return "void", stake
    gross = stake
    for status, odds in legs:
        gross *= odds if status == "won" else 1.0
    if gross > config.TAX_THRESHOLD:
        gross *= 1 - config.TAX_RATE
    return "won", round(gross, 2)
