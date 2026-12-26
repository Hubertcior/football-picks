"""Rozliczanie kuponów na podstawie wyników z football-data.co.uk."""
from datetime import datetime

import pandas as pd

from . import config, store
from .selection import leg_status, payout


def _same(leg: dict, results: pd.DataFrame):
    same = results[(results.league == leg["league"]) & (results.home == leg["home"]) & (results.away == leg["away"])]
    return same, (same["date"] - pd.Timestamp(leg["match_date"])).dt.days


def played(leg: dict, results: pd.DataFrame):
    """Wiersz z wynikiem tego meczu albo None."""
    same, gap = _same(leg, results)
    exact = same[gap.abs() <= 1]
    return exact.iloc[0] if len(exact) else None


def leg_result(leg: dict, results: pd.DataFrame, now: datetime) -> tuple[str, str | None] | None:
    """(status, wynik) albo None, gdy wyniku jeszcze nie ma."""
    planned = pd.Timestamp(leg["match_date"])
    same, gap = _same(leg, results)
    if (r := played(leg, results)) is not None:
        return leg_status(leg["selection"], r.hg, r.ag), f"{int(r.hg)}:{int(r.ag)}"
    waited = (pd.Timestamp(now.date()) - planned).days
    if ((gap > 1) & (gap <= 330)).any() or waited > config.VOID_AFTER_DAYS:
        return "void", None  # mecz przełożony lub nierozegrany: zwrot stawki
    return None


def settle(db, results: pd.DataFrame, now: datetime) -> int:
    count = 0
    for c in store.coupons(db):
        if c["status"]:
            continue
        with db:
            for leg in c["legs"]:
                if leg["status"] is None and (res := leg_result(leg, results, now)):
                    leg["status"] = res[0]
                    db.execute("INSERT INTO leg_results VALUES(?,?,?,?)", (c["id"], leg["idx"], *res))
            statuses = [x["status"] for x in c["legs"]]
            if None in statuses and "lost" not in statuses:
                continue
            status, paid = payout(c["stake"], [(x["status"], x["odds"]) for x in c["legs"] if x["status"]])
            db.execute("INSERT INTO settlements VALUES(?,?,?,?)",
                       (c["id"], now.isoformat(timespec="seconds"), status, paid))
            count += 1
    # druga noga przegranego kuponu też dostaje wynik, gdy się pojawi
    for c in store.coupons(db):
        for leg in c["legs"]:
            if c["status"] and leg["status"] is None and (res := leg_result(leg, results, now)):
                with db:
                    db.execute("INSERT INTO leg_results VALUES(?,?,?,?)", (c["id"], leg["idx"], *res))
    return count
