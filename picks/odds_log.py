"""Dziennik kursów: co rano średnia rynku i kurs typu (1X2 zwykle Betclic) dla każdego meczu z oferty.

Plik tylko rośnie. Nic z niego nie czyta: posłuży do zmierzenia po kilku miesiącach, czy Betclic
płaci czasem więcej, niż wynika z rynku. Wyniki meczów są już w historii z football-data.co.uk.
"""
import csv

from . import config

SELS = "hdaou"
FIELDS = ["day", "league", "date", "home", "away", "kickoff", *(f"avg_{s}" for s in SELS), *(f"price_{s}" for s in SELS), "source"]
KEY = ("day", "league", "date", "home", "away")


def append(fixtures: list[dict], day: str) -> int:
    """Dopisuje kursy z danego dnia. Powtórny przebieg tego samego dnia niczego nie dubluje. Zwraca liczbę nowych wierszy."""
    path, known = config.ODDS_LOG_PATH, set()
    if path.exists():
        with path.open(encoding="utf-8", newline="") as f:
            known = {tuple(r[k] for k in KEY) for r in csv.DictReader(f)}
    rows = [{"day": day, "league": m["league"], "date": m["date"].date().isoformat(), "home": m["home"], "away": m["away"], "kickoff": m["kickoff"],
             **{f"avg_{s}": m[f"odds_{s}"] for s in SELS}, **{f"price_{s}": m["price"].get(s) for s in SELS}, "source": m["source"].get("h")}
            for m in fixtures]
    rows = [r for r in rows if tuple(r[k] for k in KEY) not in known]
    if rows:
        new = not path.exists()
        with path.open("a", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, FIELDS, lineterminator="\n")
            if new:
                out.writeheader()
            out.writerows(rows)
    return len(rows)
