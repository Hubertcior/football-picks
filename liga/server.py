"""Serwer ligi (FastAPI). Hasła i sesje obsługuje Supabase Auth, zasady gry pilnuje baza."""
import hashlib
import os
import secrets
from datetime import datetime, time, timedelta
from functools import lru_cache
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import httpx
import jwt
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

SITE = os.environ.get("LIGA_SITE", "https://hubertcior.github.io")
MIN_FOR_ROI = 20
WARSAW = ZoneInfo("Europe/Warsaw")

app = FastAPI(title="Liga typerów", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[SITE], allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])


def db():
    """Jedno połączenie i jedna transakcja na żądanie; błąd wycofuje wszystko."""
    # pooler Supabase w trybie transakcyjnym nie obsługuje prepared statements
    with psycopg.connect(os.environ["LIGA_DATABASE_URL"], row_factory=dict_row, prepare_threshold=None,
                         connect_timeout=10) as conn:
        yield conn


Db = Annotated[psycopg.Connection, Depends(db)]


@lru_cache
def _jwks() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(os.environ["SUPABASE_URL"] + "/auth/v1/.well-known/jwks.json", timeout=10)


def verify_token(token: str) -> str:
    """Zwraca id użytkownika z ważnego tokenu Supabase."""
    key = _jwks().get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["ES256", "RS256"], audience="authenticated",
                        issuer=os.environ["SUPABASE_URL"] + "/auth/v1", options={"require": ["exp", "sub"]})
    return claims["sub"]


def current_player(conn: Db, authorization: Annotated[str, Header()] = "") -> dict:
    try:
        player_id = verify_token(authorization.removeprefix("Bearer "))
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503, "Logowanie chwilowo nie działa. Spróbuj za chwilę.") from None
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, "Zaloguj się ponownie.") from None
    player = conn.execute("select id, nick, is_admin from liga.players where id = %s and not is_model",
                          (player_id,)).fetchone()
    if not player:  # konto w Supabase bez zaproszenia nie daje dostępu
        raise HTTPException(403, "To konto nie należy do ligi.")
    return player


Player = Annotated[dict, Depends(current_player)]


def code_hash(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def create_invite(conn, created_by=None, makes_admin=False) -> str:
    code = secrets.token_urlsafe(16)
    conn.execute("insert into liga.invites (code_hash, created_by, makes_admin) values (%s, %s, %s)",
                 (code_hash(code), created_by, makes_admin))
    return code


def _auth_admin(method: str, path: str, **kwargs) -> httpx.Response:
    key = os.environ["SUPABASE_SECRET_KEY"]
    return httpx.request(method, f"{os.environ['SUPABASE_URL']}/auth/v1/admin/{path}",
                         headers={"apikey": key}, timeout=15, **kwargs)


def create_auth_user(email: str, password: str) -> str:
    try:
        r = _auth_admin("POST", "users", json={"email": email, "password": password, "email_confirm": True})
    except httpx.HTTPError:
        raise HTTPException(503, "Rejestracja chwilowo nie działa. Spróbuj za chwilę.") from None
    if r.is_success:
        return r.json()["id"]
    error = r.json().get("error_code", "") if "json" in r.headers.get("content-type", "") else ""
    if error in ("email_exists", "user_already_exists"):
        raise HTTPException(409, "Ten e-mail ma już konto.")
    if error in ("weak_password", "validation_failed"):
        raise HTTPException(422, "Popraw e-mail albo wybierz mocniejsze hasło.")
    print(f"Supabase Auth: HTTP {r.status_code} {error}")  # bez e-maila i hasła
    raise HTTPException(503, "Rejestracja chwilowo nie działa. Spróbuj za chwilę.")


def delete_auth_user(user_id: str) -> None:
    try:
        _auth_admin("DELETE", f"users/{user_id}")
    except httpx.HTTPError:
        print("Nie usunięto konta po nieudanej rejestracji")


class Registration(BaseModel):
    code: str = Field(min_length=10, max_length=100)
    nick: str = Field(pattern=r"^[\w.-][\w .-]{1,18}[\w.-]$")
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=72)


@app.post("/api/register", status_code=201)
def register(data: Registration, conn: Db) -> dict:
    # blokada wiersza: dwie rejestracje tym samym kodem czekają na siebie
    invite = conn.execute("select makes_admin from liga.invites where code_hash = %s and used_at is null "
                          "and expires_at > now() for update", (code_hash(data.code),)).fetchone()
    if not invite:
        raise HTTPException(403, "Zaproszenie jest nieważne albo już wykorzystane.")
    if conn.execute("select 1 from liga.players where lower(nick) = lower(%s)", (data.nick,)).fetchone():
        raise HTTPException(409, "Ten nick jest zajęty.")
    user_id = create_auth_user(data.email, data.password)
    try:
        conn.execute("insert into liga.players (id, nick, is_admin) values (%s, %s, %s)",
                     (user_id, data.nick, invite["makes_admin"]))
        conn.execute("update liga.invites set used_at = now(), used_by = %s where code_hash = %s",
                     (user_id, code_hash(data.code)))
        conn.commit()
    except psycopg.Error as e:
        delete_auth_user(user_id)
        if isinstance(e, psycopg.errors.IntegrityError):
            raise HTTPException(409, "Ten nick jest zajęty albo niedozwolony.") from None
        raise
    return {"nick": data.nick}


@app.get("/api/me")
def me(player: Player) -> dict:
    return {"nick": player["nick"], "is_admin": player["is_admin"]}


@app.post("/api/invites", status_code=201)
def invite(player: Player, conn: Db) -> dict:
    if not player["is_admin"]:
        raise HTTPException(403, "Zapraszać może tylko administrator.")
    return {"code": create_invite(conn, player["id"])}


@app.get("/api/matches")
def matches(player: Player, conn: Db) -> list[dict]:
    """Mecze do obstawienia (7 dni) z moimi typami."""
    return conn.execute(
        """select m.id, m.league, m.league_name, m.home, m.away, m.kickoff, m.odds, m.probs, m.best, m.odds_at,
                  coalesce((select jsonb_object_agg(p.market, jsonb_build_object('sel', p.sel, 'odds', p.odds))
                            from liga.picks p where p.match_id = m.id and p.player_id = %s), '{}') as mine
           from liga.matches m where m.status = 'open' and m.kickoff > now() order by m.kickoff, m.home""",
        (player["id"],)).fetchall()


class PickIn(BaseModel):
    match_id: str = Field(max_length=200)
    sel: Literal["h", "d", "a", "o", "u"]


def _guarded(conn, query, params):
    try:
        return conn.execute(query, params).fetchone()
    except psycopg.Error as e:
        if e.sqlstate == "LG001":
            raise HTTPException(409, "Mecz już się rozpoczął. Typu nie można dodać ani zmienić.") from None
        if e.sqlstate == "LG003":
            raise HTTPException(404, "Nie ma takiego meczu.") from None
        raise


@app.put("/api/picks")
def put_pick(data: PickIn, player: Player, conn: Db) -> dict:
    """Dodaje typ albo zmienia go w obrębie rynku. Kurs wstawia baza (parametr 2 to wypełniacz)."""
    row = _guarded(conn, """insert into liga.picks (player_id, match_id, sel, odds) values (%s, %s, %s, 2)
        on conflict (player_id, match_id, market) do update set sel = excluded.sel, updated_at = clock_timestamp()
        returning sel, odds""", (player["id"], data.match_id, data.sel))
    return {"sel": row["sel"], "odds": float(row["odds"])}


@app.delete("/api/picks", status_code=204)
def delete_pick(match_id: str, market: Literal["1x2", "ou"], player: Player, conn: Db) -> None:
    if not _guarded(conn, "delete from liga.picks where player_id = %s and match_id = %s and market = %s returning id",
                    (player["id"], match_id, market)):
        raise HTTPException(404, "Nie masz takiego typu.")


@app.get("/api/picks")
def my_picks(player: Player, conn: Db) -> list[dict]:
    return conn.execute(
        """select m.id as match_id, m.league_name, m.home, m.away, m.kickoff, m.score, p.sel, p.odds::float as odds,
                  p.status, p.profit::float as profit
           from liga.picks p join liga.matches m on m.id = p.match_id
           where p.player_id = %s order by m.kickoff desc, m.home limit 300""", (player["id"],)).fetchall()


def period_start(period: str, now: datetime) -> datetime:
    """Tydzień od poniedziałku, sezon od 1 lipca; czas polski."""
    today = now.astimezone(WARSAW).date()
    if period == "week":
        first = today - timedelta(days=today.weekday())
    else:
        first = today.replace(year=today.year if today.month >= 7 else today.year - 1, month=7, day=1)
    return datetime.combine(first, time(), WARSAW)


@app.get("/api/ranking")
def ranking(player: Player, conn: Db, period: Literal["week", "season"] = "season") -> dict:
    """O okresie decyduje data meczu. Zwroty i typy w grze nie liczą się do wyniku."""
    since = period_start(period, datetime.now(WARSAW))
    rows = conn.execute(
        """select u.id, u.nick, u.is_model, count(p.id)::int as settled, coalesce(sum(p.profit), 0)::float as profit,
                  (sum(p.profit) / nullif(count(p.id), 0))::float as roi,
                  (avg((p.status = 'won')::int))::float as hit
           from liga.players u
           left join (select p.* from liga.picks p join liga.matches m on m.id = p.match_id
                      where p.status in ('won', 'lost') and m.kickoff >= %s) p on p.player_id = u.id
           group by u.id order by profit desc, settled desc, lower(u.nick)""", (since,)).fetchall()
    for r in rows:
        r["me"] = r.pop("id") == player["id"]
        r["roi_ranked"] = r["settled"] >= MIN_FOR_ROI
    return {"since": since.date().isoformat(), "min_for_roi": MIN_FOR_ROI, "players": rows}


@app.get("/api/health")
def health(conn: Db) -> dict:
    conn.execute("select 1")
    return {"ok": True}
