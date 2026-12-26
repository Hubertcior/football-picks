"""Zasady wyboru typów; wspólne dla backtestu i codziennej pracy."""
from itertools import combinations
from math import prod

from . import config, stats

SELECTIONS = {"h": ("1X2", "1 (gospodarze)"), "d": ("1X2", "X (remis)"), "a": ("1X2", "2 (goście)"),
              "o": ("Gole 2.5", "powyżej 2.5"), "u": ("Gole 2.5", "poniżej 2.5")}


def best_pick(probs: dict, odds: dict) -> dict | None:
    """Najlepszy typ w meczu albo None. Jeden typ na mecz, bo typy z meczu są zależne."""
    options = [{"sel": k, "odds": odds[k], "prob": probs[k], "edge": probs[k] * odds[k]}
               for k in SELECTIONS if odds.get(k) and config.MIN_ODDS <= odds[k] <= config.MAX_ODDS]
    options = [o for o in options if o["edge"] > config.MIN_EDGE]
    return max(options, key=lambda o: o["edge"]) if options else None


def suggest(probs: dict, odds: dict) -> str:
    """Typ podpowiadany na stronie: najbardziej prawdopodobny z kursem co najmniej SUGGEST_MIN_ODDS."""
    options = [s for s in SELECTIONS if odds[s] >= config.SUGGEST_MIN_ODDS] or list(SELECTIONS)
    return max(options, key=lambda s: probs[s])


def daily_coupon(matches: list[dict]) -> list[tuple[dict, str]]:
    """Kupon dnia: 1-3 typy z różnych meczów o łącznym kursie około 2.0 i największej szansie trafienia.

    Bez kartek, rożnych i fauli: te rozliczają się dopiero po kilku dniach, a kupon dnia ma mieć wynik w nocy.
    """
    options = [(i, s, m["price"][s], m["probs"][s]) for i, m in enumerate(matches) for s in m["price"]
               if (m["price"][s] or 0) >= config.DAILY_MIN_LEG and not stats.is_stat(s)]
    for low, high in config.DAILY_ODDS:
        found = []
        for n in range(1, config.DAILY_MAX_LEGS + 1):
            # typ, który z najniższymi możliwymi kursami przekracza zakres, i tak odpadnie
            fits = [o for o in options if o[2] * config.DAILY_MIN_LEG ** (n - 1) <= high]
            found += [c for c in combinations(fits, n) if len({o[0] for o in c}) == n and low <= prod(o[2] for o in c) <= high]
        if found:
            return [(matches[i], s) for i, s, _, _ in max(found, key=lambda c: prod(o[3] for o in c))]
    return []


def make_coupons(picks: list[dict]) -> list[list[dict]]:
    """Do 7 singli i do 3 podwójnych z rozłącznych par najlepszych typów."""
    ranked = sorted(picks, key=lambda p: (-p["edge"], p["home"]))[:config.MAX_SINGLES]
    pairs = [[a, b] for a, b in zip(ranked[::2], ranked[1::2])][:config.MAX_DOUBLES]
    return [[p] for p in ranked] + pairs


def leg_status(sel: str, hg: float, ag: float, totals: dict | None = None) -> str | None:
    """None oznacza, że typ czeka na statystyki meczu."""
    if stats.is_stat(sel):
        if totals is None:
            return None
        won = (totals[sel[0]] > int(sel[2:]) / 10) == (sel[1] == "o")
    elif sel[1:].isdigit():  # linia goli, np. o15 = powyżej 1.5
        won = (hg + ag > int(sel[1:]) / 10) == (sel[0] == "o")
    else:
        won = {"h": hg > ag, "d": hg == ag, "a": hg < ag, "o": hg + ag > 2.5, "u": hg + ag < 2.5,
               "hd": hg >= ag, "da": hg <= ag, "ha": hg != ag, "by": hg > 0 and ag > 0, "bn": hg == 0 or ag == 0}[sel]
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
