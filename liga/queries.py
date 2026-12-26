"""Zapytania wspólne dla serwera i codziennego automatu."""


def coupons_where(conn, where: str, args: tuple, limit: int = 200) -> list[dict]:
    return conn.execute(
        f"""select c.id, c.created_at as created, c.status, c.profit::float as profit, u.id as player_id, u.nick, u.is_model,
                  jsonb_agg(jsonb_build_object('id', m.id, 'league', m.league, 'home', m.home, 'away', m.away,
                    'date', m.match_date, 'kickoff', m.kickoff, 'sel', p.sel, 'odds', p.odds, 'prob', m.probs -> p.sel,
                    'status', p.status, 'score', m.score, 'stats', m.stats) order by m.kickoff, m.home, position(liga.market(p.sel) in 'wgbkrf')) as legs
           from liga.coupons c join liga.players u on u.id = c.player_id
             join liga.picks p on p.coupon_id = c.id join liga.matches m on m.id = p.match_id
           where {where} group by c.id, u.id order by c.created_at desc limit {limit}""", args).fetchall()


def with_reactions(conn, rows: list[dict], me, column: str = "coupon_id") -> list[dict]:
    """Dokłada reakcje z nickami. Tylko dla zalogowanych: coupons_where i profile_of trafiają też do publicznego pliku."""
    found = {}
    for r in conn.execute(f"""select r.{column} as target, r.emoji, u.nick, u.id = %s as me from liga.reactions r join liga.players u on u.id = r.player_id
                              where r.{column} = any(%s) order by r.created_at, r.id""", (me, [x["id"] for x in rows])).fetchall():
        found.setdefault(r.pop("target"), []).append(r)
    return [x | {"reactions": found.get(x["id"], [])} for x in rows]


def profile_of(conn, player_id) -> dict | None:
    """Profil gracza z kuponami: bez e-maila i uprawnień."""
    row = conn.execute("select id, nick, club, is_model, created_at as joined from liga.players where id = %s", (player_id,)).fetchone()
    return row and row | {"coupons": coupons_where(conn, "c.player_id = %s", (player_id,), 1000)}
