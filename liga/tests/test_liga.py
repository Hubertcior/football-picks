"""Testy na prawdziwym Postgresie (LIGA_TEST_DB). Podstawiamy tylko Supabase Auth."""
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pandas as pd
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

URL = os.environ["LIGA_TEST_DB"]
os.environ.update(LIGA_DATABASE_URL=URL, SUPABASE_URL="https://test.invalid", SUPABASE_SECRET_KEY="x")
from liga import server, sync  # noqa: E402

KEY, OTHER = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
SQL = "\n".join(f.read_text(encoding="utf-8") for f in sorted((Path(__file__).parents[2] / "supabase" / "migrations").glob("*.sql")))
NOW = datetime.now(timezone.utc)


def token(user, key=KEY, **over):
    claims = {"sub": str(user), "aud": "authenticated", "iss": "https://test.invalid/auth/v1", "exp": time.time() + 600} | over
    return jwt.encode(claims, key, algorithm="ES256")


@pytest.fixture()
def conn():
    with psycopg.connect(URL, autocommit=True, prepare_threshold=None) as c:
        c.execute("drop schema if exists liga cascade")
        c.execute(SQL)
        yield c


@pytest.fixture()
def api(conn, monkeypatch):
    class Jwks:
        def get_signing_key_from_jwt(self, t):
            jwt.get_unverified_header(t)
            return type("K", (), {"key": KEY.public_key()})
    monkeypatch.setattr(server, "_jwks", lambda: Jwks())
    users = {}
    monkeypatch.setattr(server, "create_auth_user", lambda email, password: users.setdefault(str(uuid.uuid4()), email) and list(users)[-1])
    monkeypatch.setattr(server, "delete_auth_user", lambda uid: users.pop(uid))
    client = TestClient(server.app, raise_server_exceptions=False)
    client.users = users
    return client


def player(conn, nick="Ala", admin=False):
    uid = uuid.uuid4()
    conn.execute("insert into liga.players (id, nick, is_admin) values (%s, %s, %s)", (uid, nick, admin))
    return {"Authorization": "Bearer " + token(uid)}, uid


def match(conn, mid="m1", hours=5.0, home="A", away="B", odds='{"h":2.1,"d":3.4,"a":3.6,"o":1.9,"u":1.95}'):
    kick = datetime.now(timezone.utc) + timedelta(hours=hours)
    conn.execute("insert into liga.matches values (%s,'E0','Premier League',%s,%s,%s,%s,%s,'{}','h',now(),'open',null)",
                 (mid, home, away, kick.date(), kick, odds))


def start(conn, mid="m1"):
    conn.execute("update liga.matches set kickoff = now() - interval '1 second' where id = %s", (mid,))


def put(api, h, sel="h", mid="m1", **extra):
    return api.put("/api/picks", headers=h, json={"match_id": mid, "sel": sel, **extra})


def invite(conn, **kw):
    return server.create_invite(conn, **kw)


def reg(code, nick="Ola", **over):
    return {"code": code, "nick": nick, "email": f"{nick}@example.com", "password": "dlugiehaslo"} | over


# --- konta ---
def test_rejestracja_tylko_z_zaproszenia_i_raz(api, conn):
    assert api.post("/api/register", json=reg("zmyslony-kod-123")).status_code == 403
    code = invite(conn)
    assert api.post("/api/register", json=reg(code)).status_code == 201
    assert api.post("/api/register", json=reg(code, "Ela")).status_code == 403
    assert len(api.users) == 1
    assert conn.execute("select count(*) from liga.invites where code_hash = %s", (code,)).fetchone()[0] == 0


def test_wygasle_zaproszenie(api, conn):
    code = invite(conn)
    conn.execute("update liga.invites set expires_at = now()")
    assert api.post("/api/register", json=reg(code)).status_code == 403


def test_nieudana_rejestracja_nie_zuzywa_zaproszenia(api, conn):
    player(conn, "Zajety")
    code = invite(conn)
    assert api.post("/api/register", json=reg(code, "zajety")).status_code == 409
    assert api.post("/api/register", json=reg(code, "Model")).status_code == 409
    assert api.post("/api/register", json=reg(code, "<b>x</b>")).status_code == 422
    assert api.post("/api/register", json=reg(code, password="krotkie")).status_code == 422
    assert api.users == {}
    assert api.post("/api/register", json=reg(code, "Wolny")).status_code == 201


def test_blad_bazy_po_utworzeniu_konta_sprzata(api, conn, monkeypatch):
    code = invite(conn)
    _, uid = player(conn, "Ala")
    monkeypatch.setattr(server, "create_auth_user", lambda e, p: api.users.setdefault(str(uid), e) and str(uid))
    assert api.post("/api/register", json=reg(code)).status_code == 409
    assert api.users == {}


@pytest.mark.skipif(os.environ.get("LIGA_TEST_CONCURRENT") != "1", reason="PGlite ma jedno połączenie; test działa w CI")
def test_dwie_rejestracje_naraz_jednym_kodem(api, conn):
    code = invite(conn)
    with ThreadPoolExecutor(5) as pool:
        got = list(pool.map(lambda i: api.post("/api/register", json=reg(code, f"Gracz{i}")).status_code, range(5)))
    assert sorted(got) == [201, 403, 403, 403, 403] and len(api.users) == 1


def test_dostep_wymaga_waznego_tokenu_i_konta_w_lidze(api, conn):
    _, uid = player(conn)
    bad = ["", "Bearer", "Bearer abc", "Bearer " + token(uid, OTHER), "Bearer " + token(uid, exp=time.time() - 5),
           "Bearer " + token(uid, aud="anon"), "Bearer " + token(uid, iss="https://zly.invalid"),
           "Bearer " + jwt.encode({"sub": str(uid), "aud": "authenticated", "exp": time.time() + 99}, None, algorithm="none")]
    for path in ("me", "matches", "picks", "ranking"):
        for value in bad:
            assert api.get(f"/api/{path}", headers={"Authorization": value}).status_code == 401, (path, value[:20])
        assert api.get(f"/api/{path}").status_code == 401
    assert api.get("/api/me", headers={"Authorization": "Bearer " + token(uuid.uuid4())}).status_code == 403
    assert api.get("/api/me", headers={"Authorization": "Bearer " + token(sync.MODEL)}).status_code == 403


def test_zaprasza_tylko_admin(api, conn):
    h, _ = player(conn)
    a, _ = player(conn, "Szef", admin=True)
    assert api.post("/api/invites", headers=h).status_code == 403
    code = api.post("/api/invites", headers=a).json()["code"]
    assert api.post("/api/register", json=reg(code)).status_code == 201
    assert conn.execute("select is_admin from liga.players where nick = 'Ola'").fetchone()[0] is False


# --- typy ---
def test_kurs_bierze_serwer(api, conn):
    h, _ = player(conn)
    match(conn)
    assert put(api, h, "h", odds=99).json() == {"sel": "h", "odds": 2.1}
    conn.execute("""update liga.matches set odds = '{"h":1.5,"d":4,"a":6,"o":1.9,"u":1.95}'""")
    assert api.get("/api/picks", headers=h).json()[0]["odds"] == 2.1       # zapisany kurs się nie rusza
    assert put(api, h, "a").json() == {"sel": "a", "odds": 6.0}            # zmiana typu bierze bieżący kurs
    assert put(api, h, "o").status_code == 200                             # drugi rynek to osobny typ
    assert len(api.get("/api/picks", headers=h).json()) == 2


def test_blokada_po_rozpoczeciu(api, conn):
    h, uid = player(conn)
    match(conn)
    match(conn, "m2")
    put(api, h, "h")
    start(conn)
    start(conn, "m2")
    assert put(api, h, "a").status_code == 409
    assert put(api, h, "h").status_code == 409
    assert put(api, h, "h", "m2").status_code == 409
    assert api.delete("/api/picks", params={"match_id": "m1", "market": "1x2"}, headers=h).status_code == 409
    assert api.get("/api/matches", headers=h).json() == []
    for q in ("update liga.picks set sel = 'a'", "update liga.picks set odds = 50", "delete from liga.picks",
              "update liga.picks set sel = 'a', status = 'won', profit = 9"):
        with pytest.raises(psycopg.Error, match="rozpoczął"):               # nawet z pominięciem serwera
            conn.execute(q)
    assert float(conn.execute("select odds from liga.picks").fetchone()[0]) == 2.1


def test_usuniecie_konta_kasuje_typy(api, conn):
    assert api.post("/api/register", json=reg(invite(conn))).status_code == 201
    uid = conn.execute("select id from liga.players where nick = 'Ola'").fetchone()[0]
    match(conn)
    conn.execute("insert into liga.picks (player_id, match_id, sel, odds) values (%s, 'm1', 'h', 2)", (uid,))
    start(conn)
    conn.execute("delete from liga.players where id = %s", (uid,))
    assert conn.execute("select count(*) from liga.picks").fetchone()[0] == 0


def test_usuwanie_i_cudze_typy(api, conn):
    a, _ = player(conn)
    b, _ = player(conn, "Bob")
    match(conn)
    put(api, a)
    assert api.delete("/api/picks", params={"match_id": "m1", "market": "1x2"}, headers=b).status_code == 404
    assert api.get("/api/matches", headers=b).json()[0]["mine"] == {}
    assert api.get("/api/matches", headers=a).json()[0]["mine"]["1x2"]["sel"] == "h"
    assert api.delete("/api/picks", params={"match_id": "m1", "market": "1x2"}, headers=a).status_code == 204
    assert api.get("/api/picks", headers=a).json() == []


def test_zle_dane(api, conn):
    h, _ = player(conn)
    match(conn)
    assert put(api, h, "h", "nie-ma").status_code == 404
    assert put(api, h, "x").status_code == 422


# --- rozliczenia ---
def results(*rows):
    df = pd.DataFrame(rows, columns=["date", "home", "away", "hg", "ag"])
    df["league"], df["date"] = "E0", pd.to_datetime(df["date"])
    return df


def dict_conn():
    return sync.connect()


def test_rozliczanie_za_1_punkt_i_powtorka(api, conn):
    h, _ = player(conn)
    match(conn)
    match(conn, "m2", home="C", away="D")
    put(api, h, "h"), put(api, h, "u"), put(api, h, "h", "m2")
    start(conn), start(conn, "m2")
    day = conn.execute("select match_date from liga.matches where id = 'm1'").fetchone()[0]
    with dict_conn() as c:
        assert sync.settle(c, results((day, "A", "B", 2, 1)), NOW) == 2
    with dict_conn() as c:
        assert sync.settle(c, results((day, "A", "B", 0, 5)), NOW) == 0     # poprawka wyniku nie zmienia historii
    got = {(p["match_id"], p["sel"]): (p["status"], p["profit"], p["score"]) for p in api.get("/api/picks", headers=h).json()}
    assert got == {("m1", "h"): ("won", 1.1, "2:1"), ("m1", "u"): ("lost", -1, "2:1"), ("m2", "h"): ("open", None, None)}


def test_mecz_nierozegrany_to_zwrot(api, conn):
    h, _ = player(conn)
    match(conn)
    put(api, h)
    start(conn)
    with dict_conn() as c:
        sync.settle(c, results(("2020-01-01", "A", "B", 1, 0)), NOW + timedelta(days=40))
    assert api.get("/api/picks", headers=h).json()[0]["status"] == "void"
    assert next(p for p in api.get("/api/ranking", headers=h).json()["players"] if p["me"])["settled"] == 0


def test_synchronizacja_i_typy_modelu(api, conn):
    h, _ = player(conn)
    kick = lambda hrs: (datetime.now(timezone.utc) + timedelta(hours=hrs)).isoformat()
    def offers(price, hrs=5):
        return {"fetched_at": NOW.isoformat(), "matches": [
            {"id": i, "league": "E0", "league_name": "PL", "home": i, "away": "B", "date": "2026-12-26", "kickoff": kick(x), "best": "o",
             "picks": {s: {"odds": price, "prob": .5} for s in "hdaou"}} for i, x in (("m1", hrs), ("m9", 90))]}
    with dict_conn() as c:
        sync.upsert_matches(c, offers(1.8))
        assert sync.add_model_picks(c) == 1                                 # tylko najbliższa doba
    with dict_conn() as c:
        sync.upsert_matches(c, offers(1.7))
        assert sync.add_model_picks(c) == 0
    assert float(conn.execute("select odds from liga.picks").fetchone()[0]) == 1.8
    start(conn)
    with dict_conn() as c:
        sync.upsert_matches(c, offers(9))                                   # rozpoczętego meczu nie da się „odblokować”
    assert [m["id"] for m in api.get("/api/matches", headers=h).json()] == ["m9"]


# --- ranking ---
def test_ranking(api, conn):
    a, ua = player(conn, "Ala")
    b, ub = player(conn, "Bob")
    def add(uid, i, won, ago):
        mid = f"{uid}{i}"
        match(conn, mid)
        conn.execute("insert into liga.picks (player_id, match_id, sel, odds) values (%s, %s, 'h', 2)", (uid, mid))
        conn.execute("update liga.matches set kickoff = %s where id = %s", (ago, mid))
        conn.execute("update liga.picks set status = %s, profit = %s where match_id = %s", ("won" if won else "lost", 1.1 if won else -1, mid))
    now = datetime.now(timezone.utc)
    week = server.period_start("week", now)
    for i in range(20):
        add(ua, i, i % 2 == 0, week - timedelta(hours=1))
    for i in range(3):
        add(ub, i, True, week + timedelta(seconds=i))
    match(conn, "open")
    put(api, b, "h", "open")
    season = {p["nick"]: p for p in api.get("/api/ranking", headers=a).json()["players"]}
    assert set(season) == {"Ala", "Bob", "Model"} and season["Model"]["is_model"]
    assert season["Ala"]["profit"] == pytest.approx(1) and season["Ala"]["roi"] == pytest.approx(.05)
    assert season["Ala"]["hit"] == .5 and season["Ala"]["settled"] == 20 and season["Ala"]["roi_ranked"] and season["Ala"]["me"]
    assert season["Bob"]["settled"] == 3 and not season["Bob"]["roi_ranked"] and season["Bob"]["profit"] == pytest.approx(3.3)
    weekly = {p["nick"]: p for p in api.get("/api/ranking?period=week", headers=a).json()["players"]}
    assert weekly["Ala"]["settled"] == 0 and weekly["Ala"]["roi"] is None and weekly["Bob"]["settled"] == 3
    assert "id" not in season["Ala"] and "example.com" not in api.get("/api/ranking", headers=a).text


def test_granice_okresow():
    utc = lambda *a: datetime(*a, tzinfo=timezone.utc)
    assert server.period_start("week", utc(2026, 12, 27, 22, 30)).date().isoformat() == "2026-12-21"
    assert server.period_start("week", utc(2026, 12, 27, 23, 30)).date().isoformat() == "2026-12-28"  # w Polsce już poniedziałek
    assert server.period_start("season", utc(2026, 6, 30, 12)).date().isoformat() == "2025-07-01"
    assert server.period_start("season", utc(2026, 7, 1, 12)).date().isoformat() == "2026-07-01"


def test_baza_zamknieta_dla_przegladarki(conn):
    conn.execute("do $$ begin create role authenticated; exception when duplicate_object then null; end $$")
    conn.execute("set role authenticated")
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("select * from liga.players")
    finally:
        conn.execute("reset role")
    assert conn.execute("select bool_and(relrowsecurity) from pg_class where relnamespace = 'liga'::regnamespace and relkind = 'r'").fetchone()[0]


def test_cors_tylko_dla_naszej_strony(api):
    ask = lambda o: api.options("/api/picks", headers={"Origin": o, "Access-Control-Request-Method": "PUT"}).headers.get("access-control-allow-origin")
    assert ask("https://hubertcior.github.io") == "https://hubertcior.github.io" and ask("https://zla.example") is None
