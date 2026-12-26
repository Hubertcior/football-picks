"""Bitwy: kto widzi czyje typy, punkty i zwycięzca. Wszystko liczone z typów i wyniku meczu, nic nie jest zapisywane."""
from datetime import datetime


def hit(sel: str, home: int, away: int) -> bool:
    if sel in ("h", "d", "a"):
        return sel == ("h" if home > away else "a" if home < away else "d")
    if sel in ("by", "bn"):
        return (home > 0 and away > 0) == (sel == "by")
    line = 2.5 if len(sel) == 1 else int(sel[1:]) / 10
    return (home + away > line) == (sel[0] == "o")


def view(b: dict, players: list[dict], me, now: datetime) -> dict:
    """Bitwa oczami gracza `me`. Cudze typy są zakryte do początku meczu."""
    ready = [p for p in players if p["result"]]
    started = b["kickoff"] <= now or b["status"] != "open"
    state = "open" if not started else "void" if b["status"] == "void" or len(ready) < 2 else "done" if b["score"] else "live"
    rows = []
    for p in players:
        row = {"id": p["player_id"], "nick": p["nick"], "club": p["club"], "me": p["player_id"] == me,
               "status": "declined" if p["declined"] else "ready" if p["result"] else "waiting"}
        if p["result"] and (started or row["me"]):
            row |= {"picks": [p["result"], p["goals"], p["both_score"]], "guess": [p["guess_home"], p["guess_away"]]}
        if p["result"] and state == "done":
            home, away = map(int, b["score"].split(":"))
            row["hits"] = [hit(s, home, away) for s in row["picks"]]
            row["points"] = round(sum(float(b["odds"][s]) for s, ok in zip(row["picks"], row["hits"]) if ok), 2)
            row["miss"] = abs(p["guess_home"] - home) + abs(p["guess_away"] - away)  # przy równych punktach bliższy wynik wygrywa
        rows.append(row)
    if state == "done":
        key = lambda r: (-r["points"], r["miss"])
        best = min(key(r) for r in rows if "points" in r)
        for r in rows:
            r["won"] = "points" in r and key(r) == best
        rows.sort(key=lambda r: key(r) if "points" in r else (1, 0))
    return {"id": b["id"], "state": state, "odds": b["odds"], "mine": b["created_by"] == me, "by": b["by_nick"], "players": rows,
            "match": {k: b[k] for k in ("home", "away", "league_name", "kickoff", "score")}}


def record(battles: list[dict]) -> list[dict]:
    """Bilans z każdym rywalem: porównanie dwóch graczy, także w bitwie na więcej osób."""
    out = {}
    for b in battles:
        mine = next((p for p in b["players"] if p["me"] and "points" in p), None)
        for p in b["players"] if b["state"] == "done" and mine else []:
            if p["me"] or "points" not in p:
                continue
            r = out.setdefault(p["id"], {"id": p["id"], "nick": p["nick"], "club": p["club"], "won": 0, "lost": 0, "drawn": 0})
            a, z = (-mine["points"], mine["miss"]), (-p["points"], p["miss"])
            r["won" if a < z else "lost" if a > z else "drawn"] += 1
    return sorted(out.values(), key=lambda r: (-(r["won"] + r["lost"] + r["drawn"]), r["nick"].lower()))


def totals(battles: list[dict]) -> dict:
    """Rozstrzygnięte bitwy gracza. Równy najlepszy wynik to remis; bitwa bez jego typów się nie liczy."""
    out = {"won": 0, "lost": 0, "drawn": 0}
    for b in battles:
        mine = next((p for p in b["players"] if p["me"] and "points" in p), None)
        if b["state"] == "done" and mine:
            out["lost" if not mine["won"] else "drawn" if sum(p["won"] for p in b["players"]) > 1 else "won"] += 1
    return out


def load(conn, me, now: datetime) -> list[dict]:
    """Bitwy gracza od najnowszego meczu, bez tych, które odrzucił."""
    return _views(conn, "exists (select 1 from liga.battle_players x where x.battle_id = b.id and x.player_id = %s and not x.declined)", me, me, now)


def by_ids(conn, ids: list, now: datetime) -> list[dict]:
    """Bitwy bez punktu widzenia konkretnego gracza, do powiadomień o wyniku."""
    return _views(conn, "b.id = any(%s)", ids, None, now)


def _views(conn, where: str, arg, me, now: datetime) -> list[dict]:
    battles = conn.execute(
        f"""select b.id, b.odds, b.created_by, c.nick as by_nick, m.home, m.away, m.league_name, m.kickoff, m.status, m.score
           from liga.battles b join liga.matches m on m.id = b.match_id left join liga.players c on c.id = b.created_by
           where {where} order by m.kickoff desc, b.created_at desc""", (arg,)).fetchall()
    players = {}
    for p in conn.execute("""select p.*, u.nick, u.club from liga.battle_players p join liga.players u on u.id = p.player_id
                             where p.battle_id = any(%s) order by lower(u.nick)""", ([b["id"] for b in battles],)).fetchall():
        players.setdefault(p["battle_id"], []).append(p)
    return [view(b, players[b["id"]], me, now) for b in battles]
