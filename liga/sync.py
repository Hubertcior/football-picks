"""Codzienna synchronizacja z automatu: mecze i kursy, wyniki, rozliczenia, typy modelu.

python -m liga.sync            pełna synchronizacja
python -m liga.sync settle     tylko rozliczenie (nocą, bez powiadomień)
python -m liga.sync live       tylko rozliczenie (wieczorem, z powiadomieniami)
python -m liga.sync invite     zaproszenie dla administratora
python -m liga.sync reset NICK kod do nowego hasła (także dla administratora)
"""
import json
import os
import sys
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row

from picks import config
from picks.odds_api import load_env

from . import battles, push
from .queries import profile_of

MODEL = "00000000-0000-4000-8000-000000000001"


def connect():
    return psycopg.connect(os.environ["LIGA_DATABASE_URL"], row_factory=dict_row, prepare_threshold=None, connect_timeout=15)


def upsert_matches(conn, offers: dict) -> int:
    """Kursów i godziny meczu, który już się zaczął, nie zmieniamy."""
    for m in offers["matches"]:
        conn.execute(
            """insert into liga.matches (id, league, league_name, home, away, match_date, kickoff, odds, probs, best, odds_at, grid)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (id) do update set kickoff = excluded.kickoff, odds = excluded.odds, probs = excluded.probs,
                 best = excluded.best, odds_at = excluded.odds_at, grid = excluded.grid
               where liga.matches.status = 'open' and liga.matches.kickoff > now()""",
            (m["id"], m["league"], m["league_name"], m["home"], m["away"], m["date"], m["kickoff"],
             json.dumps({s: round(p["odds"], 2) for s, p in m["picks"].items()}),
             json.dumps({s: p["prob"] for s, p in m["picks"].items()}), m["best"], offers["fetched_at"], json.dumps(m.get("grid", {}))))
    return len(offers["matches"])


def place_daily(conn, legs: list[dict]) -> int:
    """Konto Model stawia kupon dnia ze strony. Powtórka i kupon z rozpoczętym meczem niczego nie dodają."""
    ids = [x["id"] for x in legs]
    ready = conn.execute("select count(*) as n from liga.matches where id = any(%s) and status = 'open' "
                         "and kickoff > now() + interval '1 minute'", (ids,)).fetchone()["n"]
    if not legs or ready < len(legs):
        return 0
    c = conn.execute("insert into liga.coupons (player_id, signature) values (%s, %s) on conflict do nothing returning id",
                     (MODEL, " + ".join(sorted(f"{x['id']}:{x['sel']}" for x in legs)))).fetchone()
    for x in legs if c else []:
        conn.execute("insert into liga.picks (coupon_id, match_id, sel, odds) values (%s, %s, %s, 2)", (c["id"], x["id"], x["sel"]))
    return int(c is not None)


def settle(conn, results, now: datetime) -> int:
    """Te same reguły co w kuponach modelu. Ponowne uruchomienie niczego nie zmienia."""
    from picks import stats
    from picks.selection import leg_status
    from picks.settle import leg_result, played
    todo = conn.execute("""select * from liga.matches m where (status = 'open' and kickoff <= now()) or (status = 'finished'
                             and exists (select 1 from liga.picks where match_id = m.id and status = 'open'))""").fetchall()
    for m in todo:
        leg = {"league": m["league"], "home": m["home"], "away": m["away"], "match_date": m["match_date"].isoformat(), "selection": "h"}
        if m["status"] == "open":
            found = leg_result(leg, results, now)
            if not found:
                continue
            score = found[1]
            conn.execute("update liga.matches set status = %s, score = %s where id = %s",
                         ("finished" if score else "void", score, m["id"]))
        else:
            score = m["score"]  # wynik już jest, brakowało kartek, rożnych i fauli
        row = played(leg, results)
        totals = stats.totals(row) if score and row is not None else None
        if totals:
            conn.execute("update liga.matches set stats = %s where id = %s", (json.dumps(totals), m["id"]))
        hg, ag = map(int, score.split(":")) if score else (0, 0)
        late = (now.date() - m["match_date"]).days > config.VOID_AFTER_DAYS  # statystyk nie będzie: zwrot
        for p in conn.execute("select id, sel from liga.picks where match_id = %s and status = 'open'", (m["id"],)).fetchall():
            status = leg_status(p["sel"], hg, ag, totals) if score else "void"
            if status or late:
                conn.execute("update liga.picks set status = %s where id = %s", (status or "void", p["id"]))
    # jedna przegrana kończy kupon; zwrócony mecz ma kurs 1
    return conn.execute(
        """update liga.coupons c set status = r.status,
             profit = case r.status when 'lost' then -1 when 'void' then 0 else round(r.odds, 2) - 1 end
           from (select coupon_id, exp(coalesce(sum(ln(odds)) filter (where status = 'won'), 0)) as odds,
                   case when bool_or(status = 'lost') then 'lost' when bool_or(status = 'open') then 'open'
                        when bool_and(status = 'void') then 'void' else 'won' end as status
                 from liga.picks group by coupon_id) r
           where r.coupon_id = c.id and c.status = 'open' and r.status <> 'open'""").rowcount


def new_wins(conn) -> list[dict]:
    """Wygrane, o których gracze jeszcze nie wiedzą. Oznaczamy je przed wysyłką, żeby nikt nie dostał tej samej dwa razy."""
    return conn.execute("""with fresh as (insert into liga.win_notices (coupon_id) select id from liga.coupons where status = 'won' and player_id <> %s
                             on conflict do nothing returning coupon_id)
                           select c.player_id, c.profit from liga.coupons c join fresh on fresh.coupon_id = c.id""", (MODEL,)).fetchall()


def new_battle_results(conn, now: datetime) -> list[dict]:
    """Bitwy rozstrzygnięte od ostatniej wiadomości; też oznaczane przed wysyłką."""
    ids = [r["battle_id"] for r in conn.execute("""insert into liga.battle_notices (battle_id) select b.id from liga.battles b join liga.matches m on m.id = b.match_id
                                                   where m.status <> 'open' on conflict do nothing returning battle_id""").fetchall()]
    return battles.by_ids(conn, ids, now)


def export_model(conn) -> None:
    """Publiczny profil konta Model: strona pokazuje go także bez logowania. Danych graczy tu nie ma."""
    p = profile_of(conn, MODEL)
    rows = ",\n".join(json.dumps(c, ensure_ascii=False, default=lambda x: x.isoformat() if hasattr(x, "isoformat") else str(x)) for c in p["coupons"])
    text = f'{{"nick": {json.dumps(p["nick"])}, "is_model": true, "coupons": [\n{rows}\n]}}\n'  # wiersz na kupon: małe zmiany w git
    (config.WEB_DATA / "model.json").write_text(text, encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    load_env()
    if "invite" in sys.argv:
        from .server import create_invite
        with connect() as conn:
            print(create_invite(conn, makes_admin=True))
        return 0
    if "reset" in sys.argv:
        from .server import create_reset
        with connect() as conn:
            row = conn.execute("select id from liga.players where nick = %s and not is_model", (sys.argv[-1],)).fetchone()
            print(create_reset(conn, row["id"]) if row else "Nie ma takiego gracza.")
        return 0
    from picks import history, scores
    night = "settle" in sys.argv
    only_settle = night or "live" in sys.argv
    offers = json.loads((config.WEB_DATA / "offers.json").read_text(encoding="utf-8"))
    with connect() as conn:
        n = 0 if only_settle else upsert_matches(conn, offers)
        settled = settle(conn, scores.with_scores(history.load()), datetime.now(timezone.utc))
        model = 0 if only_settle else place_daily(conn, json.loads((config.WEB_DATA / "kupon.json").read_text(encoding="utf-8"))["legs"])
        export_model(conn)
        wins = [] if night else new_wins(conn)  # w nocy nie budzimy
        fights = [] if night else new_battle_results(conn, datetime.now(timezone.utc))
        conn.commit()
        push.send(conn, push.won(wins))
        push.send(conn, push.fought(fights))
    print(f"Liga: meczów {n}, rozliczonych kuponów {settled}, nowych kuponów modelu {model}")  # bez nicków: log jest publiczny
    return 0


if __name__ == "__main__":
    sys.exit(main())
