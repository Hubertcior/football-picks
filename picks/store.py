"""Baza SQLite. Kupony i rozliczenia można tylko dopisywać: pilnują tego wyzwalacze."""
import sqlite3

from . import config

TABLES = """
CREATE TABLE IF NOT EXISTS coupons(
  id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, pick_date TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('single','double')), stake REAL NOT NULL, odds REAL NOT NULL,
  signature TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS legs(
  coupon_id INTEGER NOT NULL REFERENCES coupons(id), idx INTEGER NOT NULL,
  league TEXT NOT NULL, home TEXT NOT NULL, away TEXT NOT NULL, kickoff TEXT NOT NULL, match_date TEXT NOT NULL,
  selection TEXT NOT NULL, odds REAL NOT NULL, source TEXT NOT NULL,
  model_prob REAL NOT NULL, market_prob REAL NOT NULL, PRIMARY KEY(coupon_id, idx));
CREATE TABLE IF NOT EXISTS leg_results(
  coupon_id INTEGER NOT NULL, idx INTEGER NOT NULL, status TEXT NOT NULL CHECK(status IN ('won','lost','void')),
  score TEXT, PRIMARY KEY(coupon_id, idx), FOREIGN KEY(coupon_id, idx) REFERENCES legs(coupon_id, idx));
CREATE TABLE IF NOT EXISTS settlements(
  coupon_id INTEGER PRIMARY KEY REFERENCES coupons(id), settled_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('won','lost','void')), payout REAL NOT NULL);
"""


def connect(path=None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA recursive_triggers=ON")  # blokuje też INSERT OR REPLACE
    db.executescript(TABLES)
    for table in ("coupons", "legs", "leg_results", "settlements"):
        for action in ("UPDATE", "DELETE"):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS no_{action.lower()}_{table} BEFORE {action} ON {table} "
                       f"BEGIN SELECT RAISE(ABORT, 'zapisanych typów nie wolno zmieniać'); END")
    db.commit()
    return db


def has_coupons(db, pick_date: str) -> bool:
    return db.execute("SELECT 1 FROM coupons WHERE pick_date=? LIMIT 1", (pick_date,)).fetchone() is not None


def used_matches(db) -> set:
    return {tuple(r) for r in db.execute("SELECT league, home, away, match_date FROM legs")}


def save(db, coupons: list[list[dict]], created_at: str, pick_date: str) -> None:
    """Wszystkie kupony dnia albo żaden (jedna transakcja)."""
    with db:
        for legs in coupons:
            odds = 1.0
            for x in legs:
                odds *= x["odds"]
            signature = " + ".join(f"{x['league']}|{x['match_date']}|{x['home']}|{x['away']}" for x in legs)
            cid = db.execute(
                "INSERT INTO coupons(created_at,pick_date,kind,stake,odds,signature) VALUES(?,?,?,?,?,?)",
                (created_at, pick_date, "single" if len(legs) == 1 else "double", config.STAKE,
                 round(odds, 4), signature)).lastrowid
            db.executemany("INSERT INTO legs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [
                (cid, i, x["league"], x["home"], x["away"], x["kickoff"], x["match_date"], x["sel"], x["odds"],
                 x["source"], x["prob"], x["market_prob"]) for i, x in enumerate(legs)])


def coupons(db) -> list[dict]:
    """Kupony z nogami i rozliczeniem, od najnowszych."""
    legs = {}
    for r in db.execute("SELECT l.*, r.status, r.score FROM legs l LEFT JOIN leg_results r USING(coupon_id, idx) "
                        "ORDER BY coupon_id, idx"):
        legs.setdefault(r["coupon_id"], []).append(dict(r))
    rows = db.execute("SELECT c.*, s.status, s.payout, s.settled_at FROM coupons c "
                      "LEFT JOIN settlements s ON s.coupon_id=c.id ORDER BY pick_date DESC, id")
    return [dict(r) | {"legs": legs[r["id"]]} for r in rows]
