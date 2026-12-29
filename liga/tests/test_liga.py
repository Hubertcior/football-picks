"""Testy na prawdziwym Postgresie (LIGA_TEST_DB). Podstawiamy tylko Supabase Auth."""
import json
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
FILES = sorted((Path(__file__).parents[2] / "supabase" / "migrations").glob("*.sql"))
SQL = "\n".join(f.read_text(encoding="utf-8") for f in FILES)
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


def leg(sel="h", mid="m1", odds=None):
    return {"match_id": mid, "sel": sel, "odds": odds or {"h": 2.1, "d": 3.4, "a": 3.6, "o": 1.9, "u": 1.95}[sel]}


def put(api, h, *legs):
    return api.post("/api/coupons", headers=h, json={"legs": list(legs) or [leg()]})


def edit(api, h, cid, *legs):
    return api.put(f"/api/coupons/{cid}", headers=h, json={"legs": list(legs)})


def coupons(api, h):
    return api.get("/api/coupons", headers=h).json()


def kick(conn, minutes, mid="m1"):
    conn.execute("update liga.matches set kickoff = now() + make_interval(secs => %s) where id = %s", (minutes * 60, mid))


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
    for path in ("me", "matches", "coupons", "ranking", "feed", "friends", "battles", f"players/{uuid.uuid4()}"):
        for value in bad:
            assert api.get(f"/api/{path}", headers={"Authorization": value}).status_code == 401, (path, value[:20])
        assert api.get(f"/api/{path}").status_code == 401
    assert api.get("/api/me", headers={"Authorization": "Bearer " + token(uuid.uuid4())}).status_code == 403
    assert api.get("/api/me", headers={"Authorization": "Bearer " + token(sync.MODEL)}).status_code == 403


def pair(api, h):
    r = api.get("/api/friends", headers=h).json()
    return {k: [x["nick"] for x in v] for k, v in r.items()}


def test_kazdy_zaprasza_i_od_razu_ma_znajomego(api, conn):
    h, uid = player(conn)
    code = api.post("/api/invites", headers=h).json()["code"]
    assert api.post("/api/register", json=reg(code)).status_code == 201
    assert conn.execute("select is_admin from liga.players where nick = 'Ola'").fetchone()[0] is False
    assert pair(api, h) == {"friends": ["Ola"], "incoming": [], "outgoing": []}
    assert api.post("/api/register", json=reg(invite(conn), "Ela")).status_code == 201  # link bez autora: bez znajomości
    assert pair(api, h)["friends"] == ["Ola"]


def test_limit_zaproszen(api, conn):
    h, uid = player(conn)
    a, _ = player(conn, "Szef", admin=True)
    codes = [api.post("/api/invites", headers=h) for _ in range(server.MAX_INVITES)]
    assert {r.status_code for r in codes} == {201}
    assert api.post("/api/invites", headers=h).status_code == 409
    conn.execute("update liga.invites set expires_at = now() where code_hash = %s", (server.code_hash(codes[0].json()["code"]),))
    assert api.post("/api/invites", headers=h).status_code == 201  # wygasły zwalnia miejsce
    assert {api.post("/api/invites", headers=a).status_code for _ in range(server.MAX_INVITES + 1)} == {201}


def test_znajomi_zaproszenie_przyjecie_i_usuniecie(api, conn):
    (a, ala), (b, bea), (c, _) = player(conn), player(conn, "Bea"), player(conn, "Cela")
    add = lambda h, uid: api.post(f"/api/friends/{uid}", headers=h)
    drop = lambda h, uid: api.delete(f"/api/friends/{uid}", headers=h).status_code
    assert add(a, bea).json() == {"accepted": False} == add(a, bea).json()  # ponowienie nie przyjmuje za kogoś
    assert pair(api, a) == {"friends": [], "incoming": [], "outgoing": ["Bea"]}
    assert pair(api, b) == {"friends": [], "incoming": ["Ala"], "outgoing": []}
    assert api.get("/api/me", headers=b).json()["requests"] == 1 and api.get("/api/me", headers=a).json()["requests"] == 0
    assert pair(api, c) == {"friends": [], "incoming": [], "outgoing": []}
    assert add(b, ala).json() == {"accepted": True} == add(a, bea).json()
    assert pair(api, a)["friends"] == ["Bea"] and pair(api, b)["friends"] == ["Ala"]
    assert api.get("/api/me", headers=b).json()["requests"] == 0
    assert drop(c, ala) == 204 and pair(api, a)["friends"] == ["Bea"]  # obcy nic nie zepsuje
    assert drop(b, ala) == 204 and pair(api, a) == {"friends": [], "incoming": [], "outgoing": []}
    add(a, bea)
    assert drop(b, ala) == 204 and pair(api, a)["outgoing"] == []  # odrzucenie
    assert add(a, ala).status_code == 422 and add(a, sync.MODEL).status_code == 404 and add(a, uuid.uuid4()).status_code == 404
    add(a, bea)
    conn.execute("delete from liga.players where id = %s", (bea,))
    assert pair(api, a)["outgoing"] == []


def test_kupony_tylko_znajomych(api, conn):
    (a, ala), (b, bea), (c, cela) = player(conn), player(conn, "Bea"), player(conn, "Cela")
    match(conn, hours=.01)
    for h in (a, b, c):
        assert put(api, h).status_code == 201
    nicks = lambda h, q: sorted(x["nick"] for x in api.get("/api/feed?" + q, headers=h).json())
    api.post(f"/api/friends/{bea}", headers=a)
    assert nicks(a, "when=all&friends=true") == []  # samo zaproszenie nie wystarczy
    api.post(f"/api/friends/{ala}", headers=b)
    for q in ("when=all", "when=today"):
        assert nicks(a, q + "&friends=true") == ["Bea"] and nicks(b, q + "&friends=true") == ["Ala"] and nicks(c, q + "&friends=true") == []
        assert nicks(a, q) == ["Ala", "Bea", "Cela"]


# --- kupony ---
def test_laczony_kupon_i_kurs_z_serwera(api, conn):
    h, _ = player(conn)
    match(conn), match(conn, "m2")
    assert put(api, h, leg(odds=99)).status_code == 409                      # podmieniony albo nieaktualny kurs
    assert coupons(api, h) == []
    assert put(api, h, leg(), leg("o", "m2")).status_code == 201
    (c,) = coupons(api, h)
    assert {(x["id"], x["sel"], x["odds"]) for x in c["legs"]} == {("m1", "h", 2.1), ("m2", "o", 1.9)}


def test_dodatkowe_typy_w_lidze(api, conn):
    h, _ = player(conn)
    match(conn, odds='{"h":2.1,"d":3.4,"a":3.6,"o":1.9,"u":1.95,"hd":1.3,"o15":1.25,"by":1.8}'), match(conn, "m2", home="C", away="D")
    for sel, odds in (("hd", 1.3), ("o15", 1.25), ("by", 1.8)):
        assert put(api, h, leg(sel, odds=odds)).status_code == 201, sel
    assert put(api, h, leg("by", "m2", 1.8)).status_code == 409              # tego typu nie ma w ofercie meczu
    assert put(api, h, leg("o25", odds=1.9)).status_code == 422
    day = conn.execute("select match_date from liga.matches where id = 'm1'").fetchone()[0]
    start(conn)
    with dict_conn() as c:
        assert sync.settle(c, results((day, "A", "B", 1, 0)), NOW) == 3
    assert {c["legs"][0]["sel"]: c["profit"] for c in coupons(api, h)} == {"hd": .3, "o15": -1, "by": -1}


def test_statystyki_rozliczaja_sie_pozniej(api, conn):
    h, _ = player(conn)
    match(conn, odds='{"h":2.1,"ko45":2.0,"ru95":1.8}')
    for sel, odds in (("h", 2.1), ("ko45", 2.0), ("ru95", 1.8)):
        assert put(api, h, leg(sel, odds=odds)).status_code == 201, sel
    day = conn.execute("select match_date from liga.matches").fetchone()[0]
    start(conn)
    fast = results((day, "A", "B", 1, 0))
    with dict_conn() as c:
        assert sync.settle(c, fast, NOW) == 1                                # wynik meczu od razu
        assert sync.settle(c, fast, NOW) == 0
    legs = {x["legs"][0]["sel"]: x["legs"][0] for x in coupons(api, h)}
    assert legs["ko45"]["status"] == "open" and legs["ko45"]["score"] == "1:0" and legs["ko45"]["stats"] is None
    full = fast.assign(kh=2., ka=3., rh=6., ra=4., fh=10., fa=12.)
    with dict_conn() as c:
        assert sync.settle(c, full, NOW) == 2                                # statystyki po kilku dniach
        assert sync.settle(c, full, NOW) == 0
    assert {c["legs"][0]["sel"]: c["profit"] for c in coupons(api, h)} == {"h": 1.1, "ko45": 1, "ru95": -1}
    assert coupons(api, h)[0]["legs"][0]["stats"] == {"k": 5, "r": 10, "f": 22}


def test_statystyki_nie_przyszly_zwrot(api, conn):
    h, _ = player(conn)
    match(conn, odds='{"ko45":2.0}')
    put(api, h, leg("ko45", odds=2.0))
    day = conn.execute("select match_date from liga.matches").fetchone()[0]
    start(conn)
    with dict_conn() as c:
        assert sync.settle(c, results((day, "A", "B", 1, 0)), NOW) == 0
        assert sync.settle(c, results((day, "A", "B", 1, 0)), NOW + timedelta(days=32)) == 1
    assert coupons(api, h)[0]["status"] == "void"


def test_nowe_haslo_z_linku(api, conn, monkeypatch):
    boss, boss_id = player(conn, "Szef", admin=True)
    ala, ala_id = player(conn, "Ala")
    changed = []
    monkeypatch.setattr(server, "set_auth_password", lambda uid, password: changed.append((uid, password)) or "ala@example.com")
    url = f"/api/players/{ala_id}/reset"
    assert api.post(url).status_code == 401 and api.post(url, headers=ala).status_code == 403
    assert api.post(f"/api/players/{boss_id}/reset", headers=boss).status_code == 403   # nie administrator
    assert api.post(f"/api/players/{sync.MODEL}/reset", headers=boss).status_code == 404
    old = api.post(url, headers=boss).json()["code"]
    code = api.post(url, headers=boss).json()["code"]
    use = lambda c, p="nowehaslo1": api.post("/api/password", json={"code": c, "password": p})
    assert use(old).status_code == 403                                       # nowy link unieważnia poprzedni
    assert use(code, "krotkie").status_code == 422
    assert conn.execute("select count(*) from liga.resets where code_hash = %s", (code,)).fetchone()[0] == 0  # w bazie tylko skrót
    assert use(code).json() == {"email": "ala@example.com"} and changed == [(ala_id, "nowehaslo1")]
    assert use(code).status_code == 403 and len(changed) == 1                # działa raz
    late = api.post(url, headers=boss).json()["code"]
    conn.execute("update liga.resets set expires_at = now() - interval '1 second' where used_at is null")
    assert use(late).status_code == 403


def test_nieudana_zmiana_hasla_nie_zuzywa_linku(api, conn, monkeypatch):
    boss, _ = player(conn, "Szef", admin=True)
    _, ala_id = player(conn, "Ala")
    code = api.post(f"/api/players/{ala_id}/reset", headers=boss).json()["code"]

    def broken(*a):
        raise server.HTTPException(503, "x")
    monkeypatch.setattr(server, "set_auth_password", broken)
    assert api.post("/api/password", json={"code": code, "password": "nowehaslo1"}).status_code == 503
    monkeypatch.setattr(server, "set_auth_password", lambda *a: "ala@example.com")
    assert api.post("/api/password", json={"code": code, "password": "nowehaslo1"}).status_code == 200


def test_zle_kupony(api, conn):
    h, _ = player(conn)
    match(conn)
    for bad in ([], [leg(), leg("d")], [leg()] * 21, [{"match_id": "m1", "sel": "x", "odds": 2}]):
        assert api.post("/api/coupons", headers=h, json={"legs": bad}).status_code == 422
    assert put(api, h, leg("h", "nie-ma")).status_code == 404
    assert put(api, h).status_code == 201
    assert put(api, h).status_code == 409                                    # identyczny kupon
    assert put(api, h, leg("d")).status_code == 201


def test_edycja_calego_kuponu(api, conn):
    h, _ = player(conn)
    for m in ("m1", "m2", "m3"):
        match(conn, m)
    cid = put(api, h, leg(), leg("o", "m2")).json()["id"]
    conn.execute("""update liga.matches set odds = '{"h":1.5,"d":4,"a":6,"o":1.7,"u":2.2}'""")
    assert edit(api, h, cid, leg(), leg("u", "m2", 2.2), leg("a", "m3", 6)).status_code == 200
    (c,) = coupons(api, h)                                                   # zostawiony typ trzyma stary kurs
    assert {(x["id"], x["sel"], x["odds"]) for x in c["legs"]} == {("m1", "h", 2.1), ("m2", "u", 2.2), ("m3", "a", 6)}
    assert edit(api, h, cid, leg("d", "m1", 3)).status_code == 409           # zły kurs cofa całą zmianę
    assert len(coupons(api, h)[0]["legs"]) == 3


def test_blokada_calego_kuponu_10_minut_przed_pierwszym_meczem(api, conn):
    h, _ = player(conn)
    for m in ("m1", "m2", "m3"):
        match(conn, m)
    cid = put(api, h, leg(), leg("o", "m2")).json()["id"]
    kick(conn, 10.2)
    assert edit(api, h, cid, leg(), leg("u", "m2")).status_code == 200       # chwilę przed blokadą
    kick(conn, 9.9)
    for legs in ([leg(), leg("d", "m2")], [leg("u", "m2")], [leg(), leg("u", "m2"), leg("h", "m3")], [leg("h", "m3")]):
        assert edit(api, h, cid, *legs).status_code == 409, legs             # późniejszych meczów też nie da się ruszyć
    assert api.delete(f"/api/coupons/{cid}", headers=h).status_code == 409
    for q in ("delete from liga.picks where match_id = 'm2'", "delete from liga.coupons", "update liga.coupons set signature = 'x'",
              "insert into liga.picks (coupon_id, match_id, sel, odds) select id, 'm3', 'h', 9 from liga.coupons",
              "update liga.picks set odds = 50", "update liga.picks set sel = 'a'"):
        with pytest.raises(psycopg.Error, match="zamknięta|nie można"):      # nawet z pominięciem serwera
            conn.execute(q)
    assert {(x["id"], x["sel"]) for x in coupons(api, h)[0]["legs"]} == {("m1", "h"), ("m2", "u")}


def test_nowy_kupon_do_poczatku_meczu(api, conn):
    h, _ = player(conn)
    match(conn), match(conn, "m2"), match(conn, "m3")
    kick(conn, 5)
    assert put(api, h, leg(), leg("h", "m2")).status_code == 201             # postawić można do rozpoczęcia
    cid = put(api, h, leg("h", "m2")).json()["id"]
    assert edit(api, h, cid, leg("h", "m2"), leg()).status_code == 409       # ale nie dopisać meczu tuż przed startem
    start(conn)
    assert put(api, h, leg("d"), leg("h", "m3")).status_code == 409
    assert len(coupons(api, h)) == 2


def test_anulowanie_i_cudze_kupony(api, conn):
    a, _ = player(conn)
    b, _ = player(conn, "Bob")
    match(conn)
    cid = put(api, a).json()["id"]
    assert coupons(api, b) == []
    assert edit(api, b, cid, leg("d")).status_code == 404
    assert api.delete(f"/api/coupons/{cid}", headers=b).status_code == 404
    assert api.delete(f"/api/coupons/{cid}", headers=a).status_code == 204
    assert coupons(api, a) == [] and conn.execute("select count(*) from liga.picks").fetchone()[0] == 0


def test_usuniecie_konta_kasuje_kupony(api, conn):
    assert api.post("/api/register", json=reg(invite(conn))).status_code == 201
    uid = conn.execute("select id from liga.players where nick = 'Ola'").fetchone()[0]
    match(conn)
    put(api, {"Authorization": "Bearer " + token(uid)})
    start(conn)
    conn.execute("delete from liga.players where id = %s", (uid,))
    assert conn.execute("select (select count(*) from liga.picks) + (select count(*) from liga.coupons)").fetchone()[0] == 0


def test_migracja_zachowuje_dotychczasowe_typy(conn):
    conn.execute("drop schema liga cascade")
    for f in FILES[:2]:
        conn.execute(f.read_text(encoding="utf-8"))
    _, uid = player(conn)
    match(conn), match(conn, "m2")
    for m, s in (("m1", "h"), ("m1", "o"), ("m2", "d")):
        conn.execute("insert into liga.picks (player_id, match_id, sel, odds) values (%s, %s, %s, 2)", (uid, m, s))
    start(conn)
    conn.execute(FILES[2].read_text(encoding="utf-8"))
    rows = conn.execute("select c.player_id, p.match_id, p.sel, p.odds::float from liga.picks p join liga.coupons c on c.id = p.coupon_id").fetchall()
    assert sorted(rows, key=str) == sorted([(uid, "m1", "h", 2.1), (uid, "m1", "o", 1.9), (uid, "m2", "d", 3.4)], key=str)


def test_publiczny_profil_modelu(conn, monkeypatch, tmp_path):
    monkeypatch.setattr(sync.config, "WEB_DATA", tmp_path)
    match(conn)
    read = lambda: json.loads((tmp_path / "model.json").read_text(encoding="utf-8"))
    with dict_conn() as c:
        sync.export_model(c)
        assert read() == {"nick": "Model", "is_model": True, "coupons": []}
        sync.place_daily(c, [{"id": "m1", "sel": "h"}])
        player(conn, "Tajny")
        sync.export_model(c)
        c.execute("insert into liga.reactions (player_id, coupon_id, emoji) select p.id, c.id, '🔥' from liga.players p, liga.coupons c where p.nick = 'Tajny'")
        sync.export_model(c)                                                           # reakcje z nickami nie trafiają na publiczną stronę
    assert [x["odds"] for x in read()["coupons"][0]["legs"]] == [2.1] and "Tajny" not in str(read()) and "reactions" not in str(read())


def test_kupony_graczy_i_profil(api, conn):
    a, ua = player(conn)
    b, ub = player(conn, "Bob")
    noon = datetime.combine(datetime.now(server.WARSAW).date(), datetime.min.time(), server.WARSAW).replace(hour=12)
    for i, mid in enumerate(("dzis", "jutro", "potem")):
        match(conn, mid)
    put(api, a, leg("h", "dzis"), leg("h", "potem")), put(api, b, leg("o", "jutro")), put(api, b, leg("d", "potem"))
    for i, mid in enumerate(("dzis", "jutro", "potem")):
        conn.execute("update liga.matches set kickoff = %s where id = %s", (noon + timedelta(days=i), mid))
    feed = lambda when: [(c["nick"], [x["id"] for x in c["legs"]]) for c in api.get(f"/api/feed?when={when}", headers=a).json()]
    assert feed("today") == [("Ala", ["dzis", "potem"])]                     # cały kupon, nie tylko dzisiejszy mecz
    assert feed("tomorrow") == [("Bob", ["jutro"])] and len(feed("all")) == 3
    conn.execute("update liga.coupons set status = 'won', profit = 2.4 where signature = 'potem:d'")
    r = api.get(f"/api/players/{ub}", headers=a)
    p = r.json()
    assert (p["nick"], p["me"], sorted((c["status"], c["profit"]) for c in p["coupons"])) == ("Bob", False, [("open", None), ("won", 2.4)])
    assert "is_admin" not in r.text and "email" not in r.text
    assert api.get(f"/api/players/{ua}", headers=a).json()["me"]
    assert api.get(f"/api/players/{uuid.uuid4()}", headers=a).status_code == 404
    assert api.get("/api/players/zly", headers=a).status_code == 422
    assert edit(api, a, p["coupons"][0]["id"], leg("h", "jutro")).status_code == 404  # widać, ale nie da się zmienić


# --- rozliczenia ---
def results(*rows):
    df = pd.DataFrame(rows, columns=["date", "home", "away", "hg", "ag"])
    df["league"], df["date"] = "E0", pd.to_datetime(df["date"])
    return df


def dict_conn():
    return sync.connect()


def test_rozliczanie_kuponow(api, conn):
    h, _ = player(conn)
    match(conn), match(conn, "m2", home="C", away="D"), match(conn, "m3", home="E", away="F")
    put(api, h, leg(), leg("o", "m2")), put(api, h, leg("d"), leg("h", "m3")), put(api, h, leg("h"), leg("h", "m3")), put(api, h, leg("u"))
    day = conn.execute("select match_date from liga.matches where id = 'm1'").fetchone()[0]
    for m in ("m1", "m2", "m3"):
        start(conn, m)
    with dict_conn() as c:
        assert sync.settle(c, results((day, "A", "B", 2, 0), (day, "C", "D", 3, 1)), NOW) == 3
    with dict_conn() as c:
        assert sync.settle(c, results((day, "A", "B", 0, 5), (day, "C", "D", 0, 0)), NOW) == 0  # poprawka wyniku nie zmienia historii
    got = {tuple(x["sel"] + x["id"] for x in c["legs"]): (c["status"], c["profit"]) for c in coupons(api, h)}
    assert got[("hm1", "om2")] == ("won", 2.99)                              # 2.1 * 1.9 - 1
    assert got[("um1",)] == ("won", .95)
    assert got[("dm1", "hm3")] == ("lost", -1)                               # przegrana kończy kupon przed ostatnim meczem
    assert got[("hm1", "hm3")] == ("open", None)
    later = NOW + timedelta(days=40)
    with dict_conn() as c:
        assert sync.settle(c, results(("2020-01-01", "E", "F", 1, 0)), later) == 1
    assert {c["profit"] for c in coupons(api, h)} == {2.99, .95, -1, 1.1}    # nierozegrany mecz ma kurs 1


def test_sam_mecz_nierozegrany_to_zwrot(api, conn):
    h, _ = player(conn)
    match(conn)
    put(api, h)
    start(conn)
    with dict_conn() as c:
        sync.settle(c, results(("2020-01-01", "A", "B", 1, 0)), NOW + timedelta(days=40))
    assert [(c["status"], c["profit"]) for c in coupons(api, h)] == [("void", 0)]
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
        assert sync.place_daily(c, [{"id": "m1", "sel": "o"}, {"id": "m9", "sel": "h"}]) == 1
    with dict_conn() as c:
        sync.upsert_matches(c, offers(1.7))
        assert sync.place_daily(c, [{"id": "m9", "sel": "h"}, {"id": "m1", "sel": "o"}]) == 0  # powtórka
        assert sync.place_daily(c, []) == 0
    assert [float(x[0]) for x in conn.execute("select odds from liga.picks").fetchall()] == [1.8, 1.8]
    start(conn)
    with dict_conn() as c:
        assert sync.place_daily(c, [{"id": "m1", "sel": "h"}, {"id": "m9", "sel": "h"}]) == 0  # mecz już trwa
        sync.upsert_matches(c, offers(9))                                   # rozpoczętego meczu nie da się „odblokować”
    assert [m["id"] for m in api.get("/api/matches", headers=h).json()] == ["m9"]


# --- typy łączone z jednego meczu ---
def rich(conn, mid="m1", home="A", grid=True, **probs):
    """Mecz z rozkładem wyników i kompletem kursów, jak z porannego automatu."""
    from picks import goals, stats
    p = {"h": .5, "d": .26, "a": .24, "o": .55, "u": .45} | probs
    m = goals.extend({"probs": p, "price": {s: round(1 / (x * 1.05), 2) for s, x in p.items()}, "source": {}})
    m = stats.extend(m, {"ko45": .47, "ku45": .53, "ko65": .18, "ku65": .82, "ro95": .55, "ru95": .45, "fo235": .5, "fu235": .5})
    match(conn, mid, home=home, odds=json.dumps(m["price"]))
    conn.execute("update liga.matches set probs = %s, grid = %s where id = %s", (json.dumps(m["probs"]), json.dumps(m["grid"] if grid else {}), mid))
    return m


def price(conn, *sels, mid="m1"):
    return float(conn.execute("select liga.price(m, %s) from liga.matches m where id = %s", (list(sels), mid)).fetchone()[0])


def combo(conn, *sels, mid="m1"):
    """Typy tak, jak wysyła je strona: iloczyn to kurs łączny."""
    return [leg(s, mid, price(conn, *sels, mid=mid) if i == 0 else 1) for i, s in enumerate(sels)]


def test_kupon_z_kilkoma_typami_z_jednego_meczu(api, conn):
    h, _ = player(conn)
    m = rich(conn)["price"]
    rich(conn, "m2", "C")
    assert put(api, h, leg("h", odds=m["h"]), leg("ko45", odds=m["ko45"])).status_code == 201  # wygrana i kartki
    [c] = coupons(api, h)
    assert [x["sel"] for x in c["legs"]] == ["h", "ko45"] and c["legs"][0]["odds"] * c["legs"][1]["odds"] == pytest.approx(m["h"] * m["ko45"], abs=.006)
    both = price(conn, "h", "o")
    assert max(m["h"], m["o"]) < both < m["h"] * m["o"] - .1                             # powiązane, więc taniej niż iloczyn
    assert put(api, h, leg("h", odds=m["h"]), leg("o", odds=m["o"])).status_code == 409     # iloczyn z ekranu nie przejdzie
    assert put(api, h, *combo(conn, "h", "o"), *combo(conn, "a", "by", "ku45", "fu235", mid="m2")).status_code == 201
    assert put(api, h, leg("h", odds=m["h"]), leg("d", odds=m["d"])).status_code == 422     # dwa typy tego samego rodzaju
    assert put(api, h, leg("o", odds=m["o"]), leg("u35", odds=m["u35"])).status_code == 422
    r = put(api, h, leg("u15", odds=m["u15"]), leg("by", odds=m["by"]))
    assert r.status_code == 409 and "nie da się trafić razem" in r.json()["detail"]
    rich(conn, "m3", "E", grid=False)
    assert "porannej" in put(api, h, leg("h", "m3", m["h"]), leg("o", "m3", m["o"])).json()["detail"]
    assert put(api, h, leg("h", "m3", m["h"]), leg("ko45", "m3", m["ko45"])).status_code == 201
    assert len(coupons(api, h)) == 3


def test_edycja_i_rozliczenie_laczonych(api, conn):
    h, _ = player(conn)
    m = rich(conn)["price"]
    rich(conn, "m2", "C")
    was, other = price(conn, "h", "o"), leg("h", "m2", m["h"])
    cid = put(api, h, *combo(conn, "h", "o"), other).json()["id"]
    conn.execute("update liga.matches set odds = odds || '{\"h\": 5}'")
    kept = [leg("h", odds=was), leg("o", odds=1)]
    assert edit(api, h, cid, *kept, leg("a", "m2", m["a"])).status_code == 200               # nietknięty mecz trzyma kurs
    assert edit(api, h, cid, *kept, leg("ko45", odds=m["ko45"])).status_code == 409          # zmieniony zestaw bierze nowe kursy
    assert edit(api, h, cid, *combo(conn, "h", "o", "ko45")).status_code == 200
    total = price(conn, "h", "o", "ko45")
    lost = put(api, h, *combo(conn, "h", "bn")).json()["id"]
    day = conn.execute("select match_date from liga.matches where id = 'm1'").fetchone()[0]
    start(conn)
    with dict_conn() as c:
        sync.settle(c, results((day, "A", "B", 2, 1)), NOW)
    got = {c["id"]: c for c in coupons(api, h)}
    assert got[lost]["status"] == "lost" and got[cid]["status"] == "open"                    # kartki czekają na statystyki
    assert [x["status"] for x in got[cid]["legs"]] == ["won", "won", "open"]
    full = results((day, "A", "B", 2, 1))
    for k, v in {"kh": 3, "ka": 2, "rh": 5, "ra": 5, "fh": 12, "fa": 12}.items():
        full[k] = v
    with dict_conn() as c:
        sync.settle(c, full, NOW)
    done = next(c for c in coupons(api, h) if c["id"] == cid)
    assert (done["status"], done["profit"]) == ("won", pytest.approx(total - 1, abs=.001))


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="porównanie wymaga node")
def test_kurs_w_bazie_i_na_stronie_jest_ten_sam(conn):
    import random
    import subprocess
    rnd, cases = random.Random(7), []
    for i, p in enumerate(({}, {"h": .78, "d": .14, "a": .08, "o": .7, "u": .3}, {"h": .2, "d": .32, "a": .48, "o": .36, "u": .64})):
        m = rich(conn, f"x{i}", f"X{i}", **p)
        kinds = {}
        for s in m["price"]:
            kinds.setdefault(server.market(s), []).append(s)
        for _ in range(100):
            sels = [rnd.choice(kinds[k]) for k in rnd.sample(sorted(kinds), rnd.randint(1, 6))]
            try:
                want = price(conn, *sels, mid=f"x{i}")
            except psycopg.Error as e:
                want = e.sqlstate
            cases.append({"m": {"grid": m["grid"], "picks": {s: {"odds": m["price"][s], "prob": m["probs"][s]} for s in m["price"]}}, "sels": sels, "want": want})
    code = "const C=require('./docs/coupon.js');console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(x=>{const r=C.combine(x.m,x.sels);return r.error?'LG007':r.odds})))"
    root = Path(__file__).parents[2]
    out = json.loads(subprocess.run(["node", "-e", code], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8", cwd=root, check=True).stdout)
    assert "LG007" in out and sum(x != "LG007" for x in out) > 200
    for c, got in zip(cases, out):
        assert got == c["want"] or abs(got - c["want"]) < .0101, (c["sels"], got, c["want"])


# --- bitwy ---
ODDS = {"h": 2.1, "d": 3.4, "a": 3.6, "o": 1.9, "u": 1.95, "o35": 3.0, "u35": 1.3, "by": 1.8, "bn": 2.0, "ko45": 2.0}


def friends(conn, a, *others):
    for b in others:
        conn.execute("insert into liga.friends values (%s, %s, now(), now())", (a, b))


def bet(result="h", goals="o", both="by", guess=(2, 1)):
    return {"result": result, "goals": goals, "both": both, "guess": list(guess)}


def call(api, h, rivals, picks=None, mid="m1", **over):
    x = picks or bet()
    return api.post("/api/battles", headers=h, json=x | {"match_id": mid, "rivals": [str(r) for r in rivals], "total": sum(ODDS.get(x[k], 1) for k in ("result", "goals", "both"))} | over)


def fights(api, h):
    return api.get("/api/battles", headers=h).json()


def finish(conn, score, mid="m1"):
    start(conn, mid)
    conn.execute("update liga.matches set status = 'finished', score = %s where id = %s", (score, mid))


def test_bitwa_od_wyzwania_do_wyniku(api, conn):
    (a, ala), (b, bea), (c, cel) = player(conn), player(conn, "Bea"), player(conn, "Cel")
    friends(conn, ala, bea, cel)
    match(conn, odds=json.dumps(ODDS))
    assert call(api, a, [bea, cel]).status_code == 201
    [x] = fights(api, b)["battles"]
    assert (x["state"], x["by"], x["mine"]) == ("open", "Ala", False) and "ko45" not in x["odds"]
    assert api.get("/api/me", headers=b).json()["battles"] == 1 and api.get("/api/me", headers=a).json()["battles"] == 0
    assert "picks" not in next(p for p in x["players"] if p["nick"] == "Ala")          # typy rywala zakryte
    assert next(p for p in fights(api, a)["battles"][0]["players"] if p["me"])["picks"] == ["h", "o", "by"]
    conn.execute("update liga.matches set odds = '{\"h\": 9}'")                          # późniejsza zmiana kursów bez znaczenia
    put_ = lambda h, x_: api.put(f"/api/battles/{x['id']}", headers=h, json=x_).status_code
    assert put_(b, bet("a", "u")) == 204 and put_(b, bet("h", "o35", "by", (3, 1))) == 204  # poprawka przed meczem
    assert api.get("/api/me", headers=b).json()["battles"] == 0
    start(conn)
    assert put_(b, bet()) == 409 == put_(c, bet()) and api.delete(f"/api/battles/{x['id']}", headers=a).status_code == 409
    [x] = fights(api, a)["battles"]
    assert x["state"] == "live" and next(p for p in x["players"] if p["nick"] == "Bea")["picks"] == ["h", "o35", "by"]  # odkryte
    finish(conn, "2:1")
    got = fights(api, a)
    assert [(p["nick"], p.get("points"), p["won"], p.get("hits")) for p in got["battles"][0]["players"]] == [
        ("Ala", 5.8, True, [True, True, True]), ("Bea", 3.9, False, [True, False, True]), ("Cel", None, False, None)]
    assert [(r["nick"], r["won"], r["lost"], r["drawn"]) for r in got["record"]] == [("Bea", 1, 0, 0)]  # kto nie typował, nie przegrywa
    assert [(r["nick"], r["won"], r["lost"]) for r in fights(api, b)["record"]] == [("Ala", 0, 1)] and fights(api, c)["record"] == []
    won = lambda uid: api.get(f"/api/players/{uid}", headers=c).json()["battles"]             # bilans na profilu widzi cała liga
    assert (won(ala), won(bea), won(cel)) == ({"won": 1, "lost": 0, "drawn": 0}, {"won": 0, "lost": 1, "drawn": 0}, {"won": 0, "lost": 0, "drawn": 0})
    assert coupons(api, a) == [] and api.get("/api/ranking", headers=a).json()["players"][0]["settled"] == 0


def test_bitwa_remis_rozstrzyga_dokladny_wynik(api, conn):
    (a, ala), (b, bea) = player(conn), player(conn, "Bea")
    friends(conn, bea, ala)
    for m, guess in (("m1", (0, 0)), ("m2", (2, 1))):
        match(conn, m, home=m, odds=json.dumps(ODDS))
        assert call(api, a, [bea], bet(guess=(2, 1)), m).status_code == 201
        assert api.put(f"/api/battles/{fights(api, b)['battles'][0]['id']}", headers=b, json=bet(guess=guess)).status_code == 204
        conn.execute("update liga.matches set kickoff = kickoff - interval '1 hour'")
    finish(conn, "3:1"), finish(conn, "3:1", "m2")
    r = fights(api, a)["record"][0]
    assert (r["won"], r["lost"], r["drawn"]) == (1, 0, 1)


def test_bitwa_bez_rywala_i_odwolany_mecz(api, conn):
    (a, ala), (b, bea) = player(conn), player(conn, "Bea")
    friends(conn, ala, bea)
    match(conn, odds=json.dumps(ODDS)), match(conn, "m2", home="C", odds=json.dumps(ODDS))
    call(api, a, [bea]), call(api, a, [bea], mid="m2")
    for x in fights(api, b)["battles"]:
        if x["match"]["home"] == "C":
            assert api.put(f"/api/battles/{x['id']}", headers=b, json=bet("a")).status_code == 204
    finish(conn, "2:1")
    start(conn, "m2"), conn.execute("update liga.matches set status = 'void' where id = 'm2'")
    got = fights(api, a)
    assert {x["state"] for x in got["battles"]} == {"void"} and got["record"] == []


def test_bitwa_zasady(api, conn):
    (a, ala), (b, bea), (c, cel) = player(conn), player(conn, "Bea"), player(conn, "Cel")
    friends(conn, ala, bea)
    conn.execute("insert into liga.friends (from_id, to_id) values (%s, %s)", (cel, ala))
    match(conn, odds=json.dumps(ODDS)), match(conn, "stary", home="C", odds=json.dumps(ODDS)), match(conn, "ubogi", home="D")
    start(conn, "stary")
    assert call(api, a, [cel]).status_code == 403 == call(api, a, [bea, ala]).status_code  # nieprzyjęte zaproszenie, ja sam
    assert call(api, a, []).status_code == 422 and call(api, a, [bea], bet(goals="o95"), total=1).status_code == 422
    assert call(api, a, [bea], bet(guess=(99, 0))).status_code == 422
    assert call(api, a, [bea], mid="brak").status_code == 404 and call(api, a, [bea], mid="stary").status_code == 409
    assert call(api, a, [bea], mid="ubogi").status_code == 409                             # nie ma kursu na „obie strzelą”
    assert call(api, a, [bea], total=9).status_code == 409 and fights(api, a)["battles"] == []  # nic po błędzie nie zostaje
    assert call(api, a, [bea]).status_code == 201 and call(api, a, [bea]).status_code == 409
    x = fights(api, a)["battles"][0]["id"]
    assert api.put(f"/api/battles/{x}", headers=c, json=bet()).status_code == 404 == api.delete(f"/api/battles/{x}", headers=c).status_code
    assert api.put(f"/api/battles/{x}", headers=b, json=bet(goals="o05")).status_code == 409  # linii nie ma w kursach
    assert api.delete(f"/api/battles/{x}", headers=b).status_code == 204 and fights(api, b)["battles"] == []
    assert {p["nick"]: p["status"] for p in fights(api, a)["battles"][0]["players"]} == {"Ala": "ready", "Bea": "declined"}
    assert api.delete(f"/api/battles/{x}", headers=a).status_code == 204 and fights(api, a)["battles"] == []
    call(api, a, [bea])
    start(conn)
    conn.execute("delete from liga.players where id = %s", (ala,))                          # konto autora można usunąć także po meczu
    assert fights(api, b)["battles"][0]["by"] is None


# --- reakcje ---
def test_reakcje_na_kupon(api, conn):
    (a, ala), (b, _), (c, _) = player(conn), player(conn, "Bea"), player(conn, "Cel")
    match(conn), put(api, a, leg())
    [x] = coupons(api, a)
    assert x["reactions"] == []
    url = f"/api/coupons/{x['id']}/reaction"
    say = lambda h, e: api.put(url, headers=h, json={"emoji": e})
    assert api.put(url, json={"emoji": "🔥"}).status_code == 401 and say(a, "🔥").status_code == 403 and say(b, "💩").status_code == 422
    assert api.put(f"/api/coupons/{uuid.uuid4()}/reaction", headers=b, json={"emoji": "🔥"}).status_code == 404
    assert say(b, "🔥").json() == [{"emoji": "🔥", "nick": "Bea", "me": True}]
    assert say(c, "🔥").json()[0]["me"] is False and [r["emoji"] for r in say(b, "😂").json()] == ["😂", "🔥"]  # zmiana zastępuje
    assert [r["nick"] for r in coupons(api, a)[0]["reactions"]] == ["Bea", "Cel"]
    for path in ("feed?when=all", f"players/{ala}"):
        got = api.get("/api/" + path, headers=b).json()
        assert [r["me"] for r in (got if isinstance(got, list) else got["coupons"])[0]["reactions"]] == [True, False]
    assert [r["nick"] for r in say(b, None).json()] == ["Cel"] and say(b, None).status_code == 200
    assert api.delete(f"/api/coupons/{x['id']}", headers=a).status_code == 204             # anulowany kupon zabiera reakcje
    assert conn.execute("select count(*) from liga.reactions").fetchone()[0] == 0 and say(b, "🔥").status_code == 404


def test_reakcje_na_bitwe(api, conn):
    (a, ala), (b, bea), (c, cel), (d, _) = player(conn), player(conn, "Bea"), player(conn, "Cel"), player(conn, "Dan")
    friends(conn, ala, bea, cel)
    match(conn, odds=json.dumps(ODDS)), call(api, a, [bea, cel])
    x = fights(api, a)["battles"][0]["id"]
    say = lambda h: api.put(f"/api/battles/{x}/reaction", headers=h, json={"emoji": "👏"}).status_code
    api.delete(f"/api/battles/{x}", headers=c)
    assert [say(h) for h in (a, b, c, d)] == [200, 200, 404, 404]                           # tylko grający
    finish(conn, "2:1")
    assert say(b) == 200 and [r["nick"] for r in fights(api, a)["battles"][0]["reactions"]] == ["Ala", "Bea"]


# --- powiadomienia ---
def device(n=1, host="fcm.googleapis.com"):
    return {"endpoint": f"https://{host}/x/{n}", "p256dh": "BK" + "a" * 85, "auth": "a" * 22}


@pytest.fixture
def pushed(monkeypatch):
    from py_vapid import Vapid
    v = Vapid(); v.generate_keys()
    raw = v.private_key.private_numbers().private_value.to_bytes(32, "big")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", __import__("base64").urlsafe_b64encode(raw).rstrip(b"=").decode())
    sent = []
    monkeypatch.setattr(server.push, "deliver", lambda d, m, ttl: sent.append((d["endpoint"][-1], m, ttl)) or not d["endpoint"].endswith("9"))
    return sent


def test_powiadomienie_o_wyzwaniu_i_zaproszeniu(api, conn, pushed):
    (a, ala), (b, bea), (c, cel) = player(conn), player(conn, "Bea"), player(conn, "Cel")
    friends(conn, ala, bea)
    match(conn, odds=json.dumps(ODDS))
    add = lambda h, x: api.post("/api/devices", headers=h, json=x).status_code
    assert [add(a, device(1)), add(b, device(2)), add(b, device(9)), add(c, device(3))] == [204] * 4
    assert add(b, device(host="zly.example")) == 422 == add(b, device(host="fcm.googleapis.com.zly.pl")) and api.post("/api/devices", json=device()).status_code == 401
    assert call(api, a, [bea], total=9).status_code == 409 and pushed == []             # nieudane wyzwanie nic nie wysyła
    assert call(api, a, [bea]).status_code == 201
    assert sorted(x[0] for x in pushed) == ["2", "9"] and pushed[0][1]["title"] == "Ala wyzywa Cię na bitwę" and 60 <= pushed[0][2] < 3 * 86400
    assert conn.execute("select count(*) from liga.devices where endpoint like '%9'").fetchone()[0] == 0  # wypisane urządzenie znika
    me = api.get("/api/me", headers=b).json()
    assert len(me["battle_kickoffs"]) == 1 and len(me["push_key"]) == 87
    pushed.clear()
    url = f"/api/friends/{cel}"
    assert api.post(url, headers=a).json() == {"accepted": False} == api.post(url, headers=a).json()
    assert [(x[0], x[1]["page"]) for x in pushed] == [("3", "znajomi")]                 # powtórka nie wysyła drugi raz
    add(c, device(2))                                                                  # to samo urządzenie, inny gracz
    api.request("DELETE", "/api/devices", headers=b, json={"endpoint": device(2)["endpoint"]})
    assert conn.execute("select player_id from liga.devices where endpoint like '%2'").fetchone()[0] == cel


def test_powiadomienie_o_wygranej_tylko_raz(api, conn, pushed):
    a, ala = player(conn)
    api.post("/api/devices", headers=a, json=device())
    match(conn), put(api, a, leg()), put(api, a, leg("o")), put(api, a, leg("a"))
    day = conn.execute("select match_date from liga.matches").fetchone()[0]
    start(conn)
    with dict_conn() as c:
        sync.settle(c, results((day, "A", "B", 2, 1)), NOW)
        wins = sync.new_wins(c)
        assert len(wins) == 2 and sync.new_wins(c) == []
        c.commit()
        server.push.send(c, server.push.won(wins))
    [(_, m, _)] = pushed
    assert m["title"] == "Wygrane kupony: 2" and m["body"] == "+2,00 pkt w lidze."       # 1.1 + 0.9


def test_powiadomienie_o_wyniku_bitwy(api, conn, pushed):
    (a, ala), (b, bea), (c, cel) = player(conn), player(conn, "Bea"), player(conn, "Cel")
    friends(conn, ala, bea, cel)
    for i, h in enumerate((a, b, c)):
        api.post("/api/devices", headers=h, json=device(i))
    match(conn, odds=json.dumps(ODDS)), call(api, a, [bea, cel])
    x = fights(api, b)["battles"][0]["id"]
    api.put(f"/api/battles/{x}", headers=b, json=bet("a"))
    def news():
        pushed.clear()
        with dict_conn() as k:
            got = sync.new_battle_results(k, datetime.now(timezone.utc))
            k.commit()
            server.push.send(k, server.push.fought(got))
        return {who: (m["title"], m["body"]) for who, m, _ in pushed}
    assert news() == {}                                                                # przed meczem cisza
    start(conn)
    assert news() == {}                                                                # mecz trwa
    finish(conn, "2:1")
    assert news() == {"0": ("Wygrywasz bitwę", "A – B 2:1. Twoje punkty: 5,80."), "1": ("Bitwę wygrywa Ala", "A – B 2:1. Twoje punkty: 3,70.")}  # Cel nie typował
    assert news() == {}                                                                # tylko raz
    for m, home in (("m2", "St. Pauli"), ("m3", "E"), ("m4", "F")):
        match(conn, m, home=home, odds=json.dumps(ODDS)), call(api, a, [bea], mid=m)
        if m != "m4":                                                                  # w ostatniej zabrakło rywala
            y = next(y for y in fights(api, b)["battles"] if y["match"]["home"] == home)
            api.put(f"/api/battles/{y['id']}", headers=b, json=bet())
    finish(conn, "2:1", "m2")
    assert news()["1"] == ("Remis w bitwie", "St. Pauli – B 2:1. Twoje punkty: 5,80.")
    finish(conn, "0:0", "m3"), finish(conn, "0:0", "m4")
    assert news() == {"0": ("Remis w bitwie", "E – B 0:0. Twoje punkty: 0,00."), "1": ("Remis w bitwie", "E – B 0:0. Twoje punkty: 0,00.")}
    conn.execute("delete from liga.battle_notices")
    assert news()["0"] == ("Rozstrzygnięte bitwy: 3", "Wygrane: 1.")


def test_wiadomosc_jest_podpisana_i_zaszyfrowana(monkeypatch):
    import http_ece
    import requests
    from base64 import urlsafe_b64encode
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    text = lambda b: urlsafe_b64encode(b).rstrip(b"=").decode()
    monkeypatch.setenv("VAPID_PRIVATE_KEY", text(OTHER.private_numbers().private_value.to_bytes(32, "big")))
    d = {"endpoint": device()["endpoint"], "auth": text(b"a" * 16), "p256dh": text(KEY.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))}
    seen, code = [], 201
    def fake(self, req, **kw):
        r = requests.Response()
        r.status_code, r.request = code, req
        seen.append(req)
        return r
    monkeypatch.setattr(requests.Session, "send", fake)
    assert server.push.deliver(d, {"title": "Zażółć"}, 60)
    assert json.loads(http_ece.decrypt(seen[0].body, private_key=KEY, auth_secret=b"a" * 16, version="aes128gcm")) == {"title": "Zażółć"}
    assert "k=" + server.push.public_key() in seen[0].headers["Authorization"]
    code = 410
    assert not server.push.deliver(d, {}, 60)                                          # wypisane urządzenie
    code = 500
    assert server.push.deliver(d, {}, 60)


def test_blad_wysylki_nie_psuje_wyzwania(api, conn, monkeypatch):
    a, b = player(conn), player(conn, "Bea")
    friends(conn, a[1], b[1])
    match(conn, odds=json.dumps(ODDS))
    api.post("/api/devices", headers=b[0], json=device())
    assert api.get("/api/me", headers=a[0]).json()["push_key"] is None                 # bez klucza strona ich nie proponuje
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "zepsuty")
    assert call(api, a[0], [b[1]]).status_code == 201


# --- ranking ---
def test_ranking(api, conn):
    a, ua = player(conn, "Ala")
    b, ub = player(conn, "Bob")
    def add(uid, i, won, ago):
        mid = f"{uid}{i}"
        match(conn, mid)
        put(api, {"Authorization": "Bearer " + token(uid)}, leg("h", mid))
        conn.execute("update liga.matches set kickoff = %s where id = %s", (ago, mid))
        conn.execute("update liga.coupons set status = %s, profit = %s where signature = %s", ("won" if won else "lost", 1.1 if won else -1, mid + ":h"))
    now = datetime.now(timezone.utc)
    week = server.period_start("week", now)
    for i in range(20):
        add(ua, i, i % 2 == 0, week - timedelta(hours=1))
    for i in range(3):
        add(ub, i, True, week + timedelta(seconds=i))
    match(conn, "open")
    put(api, b, leg("h", "open"))
    season = {p["nick"]: p for p in api.get("/api/ranking", headers=a).json()["players"]}
    assert set(season) == {"Ala", "Bob", "Model"} and season["Model"]["is_model"]
    assert season["Ala"]["profit"] == pytest.approx(1) and season["Ala"]["roi"] == pytest.approx(.05)
    assert season["Ala"]["hit"] == .5 and season["Ala"]["settled"] == 20 and season["Ala"]["roi_ranked"] and season["Ala"]["me"]
    assert season["Bob"]["settled"] == 3 and not season["Bob"]["roi_ranked"] and season["Bob"]["profit"] == pytest.approx(3.3)
    weekly = {p["nick"]: p for p in api.get("/api/ranking?period=week", headers=a).json()["players"]}
    assert weekly["Ala"]["settled"] == 0 and weekly["Ala"]["roi"] is None and weekly["Bob"]["settled"] == 3
    assert "is_admin" not in season["Ala"] and "example.com" not in api.get("/api/ranking", headers=a).text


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
    ask = lambda o: api.options("/api/coupons", headers={"Origin": o, "Access-Control-Request-Method": "PUT"}).headers.get("access-control-allow-origin")
    assert ask("https://hubertcior.github.io") == "https://hubertcior.github.io" and ask("https://zla.example") is None


# --- ulubiona drużyna i bilans bitew ---
def test_ulubiona_druzyna(api, conn):
    (a, ala), (b, bea) = player(conn), player(conn, "Bea")
    friends(conn, ala, bea)
    club = lambda h, x: api.put("/api/me/club", headers=h, json={"club": x}).status_code
    assert api.get("/api/me", headers=a).json()["club"] is None
    assert club(a, "Man City") == 204 and [club(a, x) for x in ("Legia", "", "<b>x</b>", 5)] == [422] * 4
    assert api.put("/api/me/club", json={"club": "Lens"}).status_code == 401
    assert api.get("/api/me", headers=a).json()["club"] == "Man City"
    assert api.get(f"/api/players/{ala}", headers=b).json()["club"] == "Man City"
    assert api.get("/api/friends", headers=b).json()["friends"][0]["club"] == "Man City"
    assert {p["nick"]: p["club"] for p in api.get("/api/ranking", headers=b).json()["players"] if not p["is_model"]} == {"Ala": "Man City", "Bea": None}
    assert club(a, None) == 204 and api.get("/api/me", headers=a).json()["club"] is None


def test_kluby_takie_same_na_stronie_i_serwerze():
    import re
    from liga.clubs import CLUBS
    root = Path(__file__).parents[2]
    kits = (root / "docs" / "kits.js").read_text(encoding="utf-8")
    assert set(re.findall(r'"([^"]+)": \[', kits[kits.index("const LEAGUES"):kits.index("const CLUBS")])) == CLUBS
    played = {t for r in json.loads((root / "docs" / "data" / "results.json").read_text(encoding="utf-8")) for t in r[2:4]}
    assert played <= CLUBS  # każdy klub z bieżącego sezonu można wybrać


def test_bilans_bitew_na_profilu():
    from liga.battles import totals
    p = lambda me=False, won=None: {"me": me} | ({} if won is None else {"points": 1, "won": won})
    b = lambda *players, state="done": {"state": state, "players": list(players)}
    assert totals([b(p(True, True), p(won=False)), b(p(True, False), p(won=True), p(won=False)), b(p(True, True), p(won=True)),
                   b(p(True), p(won=True), p(won=False)), b(p(True, True), state="void"), b(p(True), p(), state="live")]) == {"won": 1, "lost": 1, "drawn": 1}


def test_wieczorem_rozliczamy_z_powiadomieniem_a_w_nocy_bez(api, conn, pushed, monkeypatch, tmp_path):
    from picks import config, history, scores
    h, _ = player(conn)
    match(conn), match(conn, "m2", home="C", away="D")
    assert api.post("/api/devices", headers=h, json=device()).status_code == 204
    put(api, h, leg()), put(api, h, leg("h", "m2"))
    day = conn.execute("select match_date from liga.matches where id = 'm1'").fetchone()[0]
    start(conn), start(conn, "m2")
    monkeypatch.setattr(config, "WEB_DATA", tmp_path), monkeypatch.setattr(scores, "with_scores", lambda hist: hist), monkeypatch.setattr(sync, "load_env", lambda: None)
    (tmp_path / "offers.json").write_text('{"matches": "wieczorem nieużywane"}', encoding="utf-8")   # kursów ani kuponu AI nie ruszamy
    for mode, row, sent in (("settle", (day, "A", "B", 1, 0), 0), ("live", (day, "C", "D", 1, 0), 1)):
        monkeypatch.setattr(history, "load", lambda row=row: results(row))
        monkeypatch.setattr(sync.sys, "argv", ["sync", mode])
        assert sync.main() == 0 and len(pushed) == sent, mode
    assert {c["status"] for c in coupons(api, h)} == {"won"}


# --- odznaki ---
def slip(day, profit, status=None, legs=None, hour=15):
    """Kupon rozliczony (albo open) z ostatnim meczem w podanym dniu grudnia 2026."""
    return {"status": status or ("won" if profit > 0 else "lost"), "profit": profit,
            "legs": legs or [{"id": f"m{day}", "status": "won", "kickoff": f"2026-12-{day:02d}T{hour}:00:00+00:00"}]}


def earned(coupons, ai=(), battles_won=0, day=28):
    from liga.badges import badges
    got = badges(list(coupons), list(ai), battles_won, datetime(2026, 12, day, 12, tzinfo=timezone.utc))
    return {b["id"] for b in got if b["earned"]}, {b["id"]: b["have"] for b in got}


def test_odznaki_za_kupony_i_bitwy():
    assert earned([]) == (set(), dict.fromkeys(("first", "streak", "odds5", "odds10", "combo", "ai", "battle", "battle5"), 0))
    got, have = earned([slip(3, 1), slip(1, 1), slip(2, -1), slip(4, 1), slip(5, 0, "void"), slip(6, None, "open")], battles_won=2)
    assert got == {"first", "battle"} and (have["streak"], have["battle5"]) == (2, 2)        # kolejność według meczów; zwrot nie przerywa serii
    assert "streak" in earned([slip(3, 1), slip(4, 1), slip(5, 0, "void"), slip(6, 1), slip(7, -1)])[0]  # przegrana nie odbiera odznaki
    assert earned([slip(1, 3.99)])[0] == {"first"} and earned([slip(1, 4)])[0] == {"first", "odds5"} and "odds10" in earned([slip(1, 9.5)], battles_won=5)[0]
    pair = lambda *st: [{"id": "m1", "status": x, "kickoff": "2026-12-01T15:00:00+00:00"} for x in st]
    assert "combo" in earned([slip(1, 1, legs=pair("won", "won"))])[0]
    assert "combo" not in earned([slip(1, 1, legs=pair("won", "void")), slip(1, -1, legs=pair("won", "won", "lost"))])[0]


def test_odznaka_za_tydzien_lepszy_niz_ai():
    mine, ai = [slip(21, 1), slip(23, 1), slip(27, -1)], [slip(22, .9), slip(24, -.5)]        # tydzień 21–27 grudnia
    ai[1] |= {"status": "lost"}
    assert "ai" in earned(mine, ai)[0]
    assert "ai" not in earned(mine, ai, day=27)[0]                                            # tydzień jeszcze trwa
    assert "ai" not in earned(mine, [])[0] and "ai" not in earned(mine[:2], ai)[0]            # AI nie grało; za mało kuponów
    assert "ai" not in earned(mine, [slip(22, 1)])[0]                                         # równo to nie lepiej
    assert "ai" not in earned(mine + [slip(26, None, "open")], ai)[0] and "ai" not in earned(mine, ai + [slip(25, None, "open")])[0]
    late = [slip(20, 1, hour=23), *mine[1:]]                                                  # 20.12 23:00 UTC to już poniedziałek w Polsce
    assert "ai" in earned(late, ai)[0]


def test_odznaki_na_profilu(api, conn):
    (a, ala), (b, _) = player(conn), player(conn, "Bea")
    match(conn), put(api, a, leg("a"))
    day = conn.execute("select match_date from liga.matches where id = 'm1'").fetchone()[0]
    start(conn)
    with dict_conn() as c:
        sync.settle(c, results((day, "A", "B", 0, 1)), NOW)
    seen = api.get(f"/api/players/{ala}", headers=b).json()["badges"]
    assert [x["id"] for x in seen if x["earned"]] == ["first"] and next(x for x in seen if x["id"] == "odds5")["have"] == 3.6
    assert api.get(f"/api/players/{sync.MODEL}", headers=b).json()["badges"] is None


def test_budzik_wynikow(conn):
    """Rozszerzenia Supabase podstawiamy; godzinę ustawia strefa czasowa podmieniona w treści funkcji."""
    body = conn.execute("select pg_get_functiondef('liga.wake_results()'::regprocedure)").fetchone()[0]
    zone = lambda hour: conn.execute(body.replace("now() at time zone 'Europe/Warsaw'", f"timestamp '2026-12-27 {hour}:00'"))
    wake = lambda: conn.execute("select liga.wake_results()").fetchone()[0]
    kickoff = lambda minutes: conn.execute("update liga.matches set kickoff = now() - make_interval(mins => %s)", (minutes,))
    conn.execute("""drop schema if exists net cascade; drop schema if exists vault cascade; create schema net; create schema vault;
                    create table vault.decrypted_secrets (name text, decrypted_secret text);
                    create table net.sent (url text, body jsonb, headers jsonb);
                    create function net.http_post(url text, body jsonb, headers jsonb) returns bigint language sql
                      as 'insert into net.sent values (url, body, headers) returning 1::bigint'""")
    try:
        zone("18"), match(conn), kickoff(120)
        assert not wake()                                                   # brak tokena
        conn.execute("insert into vault.decrypted_secrets values ('github_actions', 'tajne')")
        assert wake()
        url, sent, headers = conn.execute("select * from net.sent").fetchone()
        assert url.endswith("/daily.yml/dispatches") and sent == {"ref": "main", "inputs": {"tryb": "live"}}
        assert headers["Authorization"] == "Bearer tajne"
        for minutes, expected in ((-60, False), (100, False), (111, True), (299, True), (301, False)):
            kickoff(minutes)
            assert wake() is expected, minutes
        kickoff(120), zone("03")
        assert not wake()                                                   # w nocy cisza
        zone("18"), conn.execute("update liga.matches set status = 'finished'")
        assert not wake()                                                   # wynik już jest
    finally:
        conn.execute("drop schema net cascade; drop schema vault cascade")


def test_budzik_poranny(conn):
    body = conn.execute("select pg_get_functiondef('liga.wake_picks()'::regprocedure)").fetchone()[0]
    zone = lambda hour: conn.execute(body.replace("now() at time zone 'Europe/Warsaw'", f"timestamp '2026-12-29 {hour}:00'"))
    wake = lambda: conn.execute("select liga.wake_picks()").fetchone()[0]
    conn.execute("""drop schema if exists net cascade; drop schema if exists vault cascade; create schema net; create schema vault;
                    create table vault.decrypted_secrets (name text, decrypted_secret text);
                    create table net.sent (url text, body jsonb, headers jsonb);
                    create function net.http_post(url text, body jsonb, headers jsonb) returns bigint language sql
                      as 'insert into net.sent values (url, body, headers) returning 1::bigint'""")
    try:
        zone("07")
        assert not wake()                                                   # brak tokena
        conn.execute("insert into vault.decrypted_secrets values ('github_actions', 'tajne')")
        assert wake()
        assert conn.execute("select body from net.sent").fetchone()[0] == {"ref": "main", "inputs": {"tryb": "run"}}
        zone("08")
        assert not wake()                                                   # druga godzina z crona
    finally:
        conn.execute("drop schema net cascade; drop schema vault cascade")
