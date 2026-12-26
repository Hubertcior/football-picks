"""Odznaki: liczone przy odczycie z rozliczonych kuponów i bitew, nic nie jest zapisywane.

Nagradzają trafność, nie częstość grania: nie ma odznak za logowanie ani za liczbę kuponów.
"""
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

WARSAW = ZoneInfo("Europe/Warsaw")
MIN_WEEK = 3  # tyle rozliczonych kuponów w tygodniu, żeby porównanie z AI coś znaczyło


def _end(c: dict) -> datetime:
    return max(datetime.fromisoformat(x["kickoff"]) for x in c["legs"])


def _weeks(coupons: list[dict]) -> dict:
    """Kupony według tygodnia ostatniego meczu, od poniedziałku, czas polski."""
    out = {}
    for c in coupons:
        day = _end(c).astimezone(WARSAW).date()
        out.setdefault(day - timedelta(days=day.weekday()), []).append(c)
    return out


def _beat_ai(mine: list[dict], ai: list[dict], now: datetime) -> int:
    """W ilu zakończonych i w całości rozliczonych tygodniach gracz miał więcej punktów niż AI."""
    weeks, theirs, today, wins = _weeks(mine), _weeks(ai), now.astimezone(WARSAW).date(), 0
    for monday, coupons in weeks.items():
        rivals = theirs.get(monday, [])
        if monday + timedelta(days=7) > today or any(c["status"] == "open" for c in coupons + rivals):
            continue
        done, other = ([c["profit"] for c in x if c["status"] in ("won", "lost")] for x in (coupons, rivals))
        wins += len(done) >= MIN_WEEK and len(other) > 0 and sum(done) > sum(other)
    return wins


def badges(coupons: list[dict], ai: list[dict], battles_won: int, now: datetime) -> list[dict]:
    """Każda odznaka: ile gracz ma (have) i ile potrzeba (need). Raz zdobyta nie znika, bo rozliczeń się nie cofa."""
    done = sorted((c for c in coupons if c["status"] in ("won", "lost")), key=_end)
    won = [c for c in done if c["status"] == "won"]
    streak = best = 0
    for c in done:
        streak = streak + 1 if c["status"] == "won" else 0
        best = max(best, streak)
    odds = max((round(c["profit"] + 1, 2) for c in won), default=0)
    # typy łączone: co najmniej dwa trafione typy z jednego meczu na wygranym kuponie
    combos = sum(max(Counter(x["id"] for x in c["legs"] if x["status"] == "won").values(), default=0) >= 2 for c in won)
    rows = [("first", len(won), 1), ("streak", best, 3), ("odds5", odds, 5), ("odds10", odds, 10), ("combo", combos, 1),
            ("ai", _beat_ai(coupons, ai, now), 1), ("battle", battles_won, 1), ("battle5", battles_won, 5)]
    return [{"id": i, "have": min(have, need), "need": need, "earned": have >= need} for i, have, need in rows]
