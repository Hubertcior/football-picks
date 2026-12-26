"""Zapytania wspólne dla serwera i codziennego automatu."""


def coupons_where(conn, where: str, args: tuple, limit: int = 200) -> list[dict]:
    return conn.execute(
        f"""select c.id, c.created_at as created, c.status, c.profit::float as profit, u.id as player_id, u.nick, u.is_model,
                  jsonb_agg(jsonb_build_object('id', m.id, 'league', m.league, 'home', m.home, 'away', m.away,
                    'date', m.match_date, 'kickoff', m.kickoff, 'sel', p.sel, 'odds', p.odds, 'prob', m.probs -> p.sel,
                    'status', p.status, 'score', m.score, 'stats', m.stats) order by m.kickoff, m.home) as legs
           from liga.coupons c join liga.players u on u.id = c.player_id
             join liga.picks p on p.coupon_id = c.id join liga.matches m on m.id = p.match_id
           where {where} group by c.id, u.id order by c.created_at desc limit {limit}""", args).fetchall()


def profile_of(conn, player_id) -> dict | None:
    """Profil gracza z kuponami: bez e-maila i uprawnień."""
    row = conn.execute("select id, nick, is_model, created_at as joined from liga.players where id = %s", (player_id,)).fetchone()
    return row and row | {"coupons": coupons_where(conn, "c.player_id = %s", (player_id,), 1000)}
