"""Serwer ligi (FastAPI). Hasła i sesje obsługuje Supabase Auth, zasady gry pilnuje baza."""
import hashlib
import os
import secrets
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
import jwt
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator

try:
    from . import battles, push
    from .badges import badges
    from .clubs import CLUBS
    from .queries import coupons_where, profile_of, with_reactions
except ImportError:  # na Vercel katalog liga/ jest katalogiem głównym
    import battles
    import push
    from badges import badges
    from clubs import CLUBS
    from queries import coupons_where, profile_of, with_reactions

SITE = os.environ.get("LIGA_SITE", "https://hubertcior.github.io")
MIN_FOR_ROI = 20
MAX_LEGS = 20
MAX_RIVALS = 5
BATTLES_SHOWN = 50
MAX_DEVICES = 10
MAX_INVITES = 5  # niewykorzystane linki jednego gracza; administrator nie ma limitu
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
    player = conn.execute("select id, nick, club, is_admin from liga.players where id = %s and not is_model",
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


def create_reset(conn, player_id) -> str:
    """Kod do ustawienia nowego hasła. Poprzedni niewykorzystany kod tego gracza przestaje działać."""
    code = secrets.token_urlsafe(16)
    conn.execute("delete from liga.resets where player_id = %s and used_at is null", (player_id,))
    conn.execute("insert into liga.resets (code_hash, player_id) values (%s, %s)", (code_hash(code), player_id))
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


def set_auth_password(user_id, password: str) -> str:
    """Zmienia hasło i zwraca e-mail konta, żeby strona mogła od razu zalogować."""
    try:
        r = _auth_admin("PUT", f"users/{user_id}", json={"password": password})
    except httpx.HTTPError:
        raise HTTPException(503, "Zmiana hasła chwilowo nie działa. Spróbuj za chwilę.") from None
    if r.is_success:
        return r.json()["email"]
    if r.status_code == 422:
        raise HTTPException(422, "Wybierz mocniejsze hasło.")
    print(f"Supabase Auth: HTTP {r.status_code}")  # bez e-maila i hasła
    raise HTTPException(503, "Zmiana hasła chwilowo nie działa. Spróbuj za chwilę.")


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
    invite = conn.execute("select makes_admin, created_by from liga.invites where code_hash = %s and used_at is null "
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
        if invite["created_by"]:  # zapraszający i nowy gracz od razu są znajomymi
            conn.execute("insert into liga.friends (from_id, to_id, accepted_at) values (%s, %s, now())",
                         (invite["created_by"], user_id))
        conn.commit()
    except psycopg.Error as e:
        delete_auth_user(user_id)
        if isinstance(e, psycopg.errors.IntegrityError):
            raise HTTPException(409, "Ten nick jest zajęty albo niedozwolony.") from None
        raise
    return {"nick": data.nick}


@app.get("/api/me")
def me(player: Player, conn: Db) -> dict:
    waiting = conn.execute("select count(*) as n from liga.friends where to_id = %s and accepted_at is null", (player["id"],)).fetchone()
    calls = conn.execute("""select m.kickoff from liga.battle_players p join liga.battles b on b.id = p.battle_id join liga.matches m on m.id = b.match_id
                            where p.player_id = %s and p.result is null and not p.declined and m.status = 'open' and m.kickoff > now()""", (player["id"],)).fetchall()
    return {"id": player["id"], "nick": player["nick"], "club": player["club"], "is_admin": player["is_admin"], "requests": waiting["n"], "battles": len(calls),
            "battle_kickoffs": [c["kickoff"] for c in calls], "push_key": push.public_key()}


class Club(BaseModel):
    club: str | None  # None usuwa ulubioną drużynę

    @field_validator("club")
    @classmethod
    def known(cls, club):
        if club is not None and club not in CLUBS:
            raise ValueError("nie ma takiej drużyny")
        return club


@app.put("/api/me/club", status_code=204)
def set_club(data: Club, player: Player, conn: Db) -> None:
    conn.execute("update liga.players set club = %s where id = %s", (data.club, player["id"]))
    conn.commit()


@app.post("/api/invites", status_code=201)
def invite(player: Player, conn: Db) -> dict:
    """Jednorazowy link do założenia konta. Może go utworzyć każdy gracz."""
    active = conn.execute("select count(*) as n from liga.invites where created_by = %s and used_at is null and expires_at > now()",
                          (player["id"],)).fetchone()
    if active["n"] >= MAX_INVITES and not player["is_admin"]:
        raise HTTPException(409, f"Masz już {MAX_INVITES} niewykorzystanych linków. Każdy wygasa po 7 dniach.")
    code = create_invite(conn, player["id"])
    conn.commit()
    return {"code": code}


@app.post("/api/players/{player_id}/reset", status_code=201)
def reset(player_id: UUID, player: Player, conn: Db) -> dict:
    if not player["is_admin"]:
        raise HTTPException(403, "Link do hasła może utworzyć tylko administrator.")
    row = conn.execute("select is_admin from liga.players where id = %s and not is_model", (player_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Nie ma takiego gracza.")
    if row["is_admin"]:  # administrator nie przejmie konta innego administratora
        raise HTTPException(403, "Hasła administratora nie można zmienić w ten sposób.")
    code = create_reset(conn, player_id)
    conn.commit()
    return {"code": code}


class NewPassword(BaseModel):
    code: str = Field(min_length=10, max_length=100)
    password: str = Field(min_length=8, max_length=72)


@app.post("/api/password")
def new_password(data: NewPassword, conn: Db) -> dict:
    row = conn.execute("update liga.resets set used_at = now() where code_hash = %s and used_at is null and expires_at > now() "
                       "returning player_id", (code_hash(data.code),)).fetchone()
    if not row:
        raise HTTPException(403, "Link jest nieważny albo już wykorzystany. Poproś administratora o nowy.")
    email = set_auth_password(row["player_id"], data.password)  # błąd wycofuje transakcję, więc link dalej działa
    conn.commit()
    return {"email": email}


@app.get("/api/matches")
def matches(player: Player, conn: Db) -> list[dict]:
    """Mecze do obstawienia (7 dni)."""
    return conn.execute(
        """select id, league, league_name, home, away, match_date as date, kickoff, odds, probs, best, odds_at, grid
           from liga.matches where status = 'open' and kickoff > now() order by kickoff, home""").fetchall()


def market(sel: str) -> str:
    """Rodzaj typu, jak liga.market w bazie: w wynik, g gole, b obie strzelą, k kartki, r rożne, f faule."""
    return "g" if sel[0] in "ou" else "b" if sel[0] == "b" else sel[0] if sel[0] in "krf" else "w"


class LegIn(BaseModel):
    match_id: str = Field(max_length=200)
    sel: str = Field(pattern=r"^([hdaou]|hd|da|ha|by|bn|[ou][01345]5|[krf][ou]\d{2,3})$")
    odds: float  # kurs widoczny na ekranie; służy tylko do wykrycia, że się zmienił


class CouponIn(BaseModel):
    legs: list[LegIn] = Field(min_length=1, max_length=MAX_LEGS)

    @field_validator("legs")
    @classmethod
    def one_per_market(cls, legs):
        if len({(x.match_id, market(x.sel)) for x in legs}) != len(legs):
            raise ValueError("jeden typ każdego rodzaju na mecz")
        return legs


ERRORS = {"LG001": (409, "Edycja tego kuponu jest już zamknięta (10 minut przed pierwszym meczem)."),
          "LG002": (409, "Tego kuponu nie można już zmienić."), "LG003": (404, "Nie ma takiego meczu."),
          "LG004": (409, "Jeden z meczów już się zaczął albo zaraz się zacznie. Usuń go z kuponu."),
          "LG005": (409, "Mecz już się zaczął, więc bitwa jest zamknięta."), "LG006": (409, "Tego typu nie ma w tej bitwie."),
          "LG007": (409, "Tych typów z jednego meczu nie da się trafić razem. Zmień jeden z nich."),
          "LG008": (409, "Tych typów nie można jeszcze połączyć. Spróbuj po porannej aktualizacji."),
          "23502": (409, "Tego typu nie ma już w ofercie. Usuń go z kuponu."),
          "23505": (409, "Masz już taki sam kupon.")}


@contextmanager
def rules():
    """Zamienia odmowę bazy na zrozumiały komunikat."""
    try:
        yield
    except psycopg.Error as e:
        if e.sqlstate not in ERRORS:
            raise
        status, text = ERRORS[e.sqlstate]
        raise HTTPException(status, text) from None


def signature(legs: list[LegIn]) -> str:
    return " + ".join(sorted(f"{x.match_id}:{x.sel}" for x in legs))


def add_legs(conn, coupon_id, legs: list[LegIn]) -> None:
    seen, priced = {}, {}  # kurs łączny z ekranu i z bazy, dla każdego meczu
    for x in sorted(legs, key=lambda x: (x.match_id, "wgbkrf".index(market(x.sel)))):  # stała kolejność blokad
        row = conn.execute("insert into liga.picks (coupon_id, match_id, sel, odds) values (%s, %s, %s, 2) returning odds",
                           (coupon_id, x.match_id, x.sel)).fetchone()
        seen[x.match_id] = seen.get(x.match_id, 1) * x.odds
        priced[x.match_id] = priced.get(x.match_id, 1) * float(row["odds"])
    several = lambda m: sum(x.match_id == m for x in legs) > 1
    for m in seen:
        if abs(seen[m] - priced[m]) > (0.011 if several(m) else 0.001):  # przy łączonym ekran i baza mogą inaczej zaokrąglić grosz
            raise HTTPException(409, "Kurs się zmienił. Sprawdź kupon i zatwierdź ponownie.")


@app.post("/api/coupons", status_code=201)
def place(data: CouponIn, player: Player, conn: Db) -> dict:
    with rules():
        row = conn.execute("insert into liga.coupons (player_id, signature) values (%s, %s) returning id",
                           (player["id"], signature(data.legs))).fetchone()
        add_legs(conn, row["id"], data.legs)
        conn.commit()
    return row


@app.put("/api/coupons/{coupon_id}")
def change(coupon_id: UUID, data: CouponIn, player: Player, conn: Db) -> dict:
    """Podmienia cały kupon. Mecze z tym samym zestawem typów zachowują swój kurs."""
    with rules():
        # ten update najpierw blokuje wiersz i sprawdza, czy edycja jest otwarta
        if not conn.execute("update liga.coupons set signature = %s, updated_at = clock_timestamp() "
                            "where id = %s and player_id = %s returning id",
                            (signature(data.legs), coupon_id, player["id"])).fetchone():
            raise HTTPException(404, "Nie masz takiego kuponu.")
        old, new = {}, {}
        for r in conn.execute("select match_id, sel from liga.picks where coupon_id = %s", (coupon_id,)).fetchall():
            old.setdefault(r["match_id"], set()).add(r["sel"])
        for x in data.legs:
            new.setdefault(x.match_id, set()).add(x.sel)
        for match_id in old:
            if new.get(match_id) != old[match_id]:
                conn.execute("delete from liga.picks where coupon_id = %s and match_id = %s", (coupon_id, match_id))
        add_legs(conn, coupon_id, [x for x in data.legs if new[x.match_id] != old.get(x.match_id)])
        conn.commit()
    return {"id": coupon_id}


@app.delete("/api/coupons/{coupon_id}", status_code=204)
def cancel(coupon_id: UUID, player: Player, conn: Db) -> None:
    with rules():
        if not conn.execute("delete from liga.coupons where id = %s and player_id = %s returning id",
                            (coupon_id, player["id"])).fetchone():
            raise HTTPException(404, "Nie masz takiego kuponu.")
        conn.commit()


@app.get("/api/coupons")
def my_coupons(player: Player, conn: Db) -> list[dict]:
    return with_reactions(conn, coupons_where(conn, "c.player_id = %s", (player["id"],)), player["id"])


@app.get("/api/feed")
def feed(player: Player, conn: Db, when: Literal["today", "tomorrow", "all"] = "today", friends: bool = False) -> list[dict]:
    """Kupony graczy (wszystkich albo tylko znajomych); dziś i jutro według dnia meczu w Polsce."""
    who, args = "true", ()
    if friends:
        who = """exists (select 1 from liga.friends f where f.accepted_at is not null
                 and ((f.from_id = %s and f.to_id = c.player_id) or (f.to_id = %s and f.from_id = c.player_id)))"""
        args = (player["id"], player["id"])
    if when == "all":
        return with_reactions(conn, coupons_where(conn, who, args, 100), player["id"])
    day = datetime.now(WARSAW).date() + timedelta(days=when == "tomorrow")
    rows = coupons_where(conn, who + """ and exists (select 1 from liga.picks x join liga.matches y on y.id = x.match_id
                                  where x.coupon_id = c.id and (y.kickoff at time zone 'Europe/Warsaw')::date = %s)""", (*args, day))
    return with_reactions(conn, rows, player["id"])


@app.get("/api/players/{player_id}")
def profile(player_id: UUID, player: Player, conn: Db) -> dict:
    """Profil widoczny dla całej ligi: bez e-maila i uprawnień."""
    row = profile_of(conn, player_id)
    if not row:
        raise HTTPException(404, "Nie ma takiego gracza.")
    now, fights, earned = datetime.now(timezone.utc), None, None
    if not row["is_model"]:
        fights = battles.totals(battles.load(conn, player_id, now))
        earned = badges(row["coupons"], coupons_where(conn, "u.is_model", (), 1000), fights["won"], now)
    return row | {"me": player_id == player["id"], "battles": fights, "badges": earned, "coupons": with_reactions(conn, row["coupons"], player["id"])}


class Reaction(BaseModel):
    emoji: Literal["🔥", "👏", "😂", "😮", "🤞"] | None  # None cofa reakcję


def react(conn, column: str, target, me, emoji: str | None) -> list[dict]:
    """Zapisuje jedyną reakcję gracza i zwraca wszystkie reakcje na ten kupon albo bitwę."""
    if emoji:
        conn.execute(f"""insert into liga.reactions (player_id, {column}, emoji) values (%s, %s, %s)
                         on conflict ({column}, player_id) do update set emoji = excluded.emoji""", (me, target, emoji))
    else:
        conn.execute(f"delete from liga.reactions where {column} = %s and player_id = %s", (target, me))
    conn.commit()
    return with_reactions(conn, [{"id": target}], me, column)[0]["reactions"]


@app.put("/api/coupons/{coupon_id}/reaction")
def react_to_coupon(coupon_id: UUID, data: Reaction, player: Player, conn: Db) -> list[dict]:
    row = conn.execute("select player_id from liga.coupons where id = %s for key share", (coupon_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Tego kuponu już nie ma.")
    if row["player_id"] == player["id"]:
        raise HTTPException(403, "Reagować możesz tylko na kupony innych graczy.")
    return react(conn, "coupon_id", coupon_id, player["id"], data.emoji)


@app.put("/api/battles/{battle_id}/reaction")
def react_to_battle(battle_id: UUID, data: Reaction, player: Player, conn: Db) -> list[dict]:
    if not conn.execute("""select 1 from liga.battles b join liga.battle_players p on p.battle_id = b.id
                           where b.id = %s and p.player_id = %s and not p.declined for key share""", (battle_id, player["id"])).fetchone():
        raise HTTPException(404, "Nie bierzesz udziału w tej bitwie.")
    return react(conn, "battle_id", battle_id, player["id"], data.emoji)


@app.get("/api/friends")
def friends(player: Player, conn: Db) -> dict:
    """Znajomi oraz zaproszenia czekające na odpowiedź: od innych (incoming) i moje (outgoing)."""
    rows = conn.execute(
        """select u.id, u.nick, u.club, f.accepted_at is not null as accepted, f.to_id = %(me)s as incoming
           from liga.friends f join liga.players u on u.id = case when f.from_id = %(me)s then f.to_id else f.from_id end
           where %(me)s in (f.from_id, f.to_id) order by lower(u.nick)""", {"me": player["id"]}).fetchall()
    pick = lambda test: [{"id": r["id"], "nick": r["nick"], "club": r["club"]} for r in rows if test(r)]
    return {"friends": pick(lambda r: r["accepted"]), "incoming": pick(lambda r: not r["accepted"] and r["incoming"]),
            "outgoing": pick(lambda r: not r["accepted"] and not r["incoming"])}


@app.post("/api/friends/{player_id}")
def befriend(player_id: UUID, player: Player, conn: Db) -> dict:
    """Wysyła zaproszenie. Gdy druga strona zaprosiła wcześniej, przyjmuje je."""
    if player_id == player["id"]:
        raise HTTPException(422, "Nie możesz dodać siebie.")
    if not conn.execute("select 1 from liga.players where id = %s and not is_model", (player_id,)).fetchone():
        raise HTTPException(404, "Nie ma takiego gracza.")
    # jedno polecenie, więc dwa zaproszenia wysłane naraz też kończą się znajomością
    row = conn.execute(
        """insert into liga.friends as f (from_id, to_id) values (%s, %s)
           on conflict (least(from_id, to_id), greatest(from_id, to_id)) do update
             set accepted_at = case when f.from_id = excluded.to_id then coalesce(f.accepted_at, now()) else f.accepted_at end
           returning accepted_at is not null as accepted, xmax = 0 as added""", (player["id"], player_id)).fetchone()
    conn.commit()
    if row.pop("added"):  # powtórzone kliknięcie nie wysyła drugiego powiadomienia
        push.send(conn, {player_id: {"title": "Zaproszenie do znajomych", "body": f"{player['nick']} chce Cię dodać do znajomych.", "page": "znajomi", "tag": "znajomi"}})
    return row


@app.delete("/api/friends/{player_id}", status_code=204)
def unfriend(player_id: UUID, player: Player, conn: Db) -> None:
    """Usuwa znajomego, odrzuca jego zaproszenie albo cofa własne."""
    conn.execute("delete from liga.friends where (from_id = %(a)s and to_id = %(b)s) or (from_id = %(b)s and to_id = %(a)s)",
                 {"a": player["id"], "b": player_id})
    conn.commit()


class BattlePicks(BaseModel):
    result: Literal["h", "d", "a"]
    goals: str = Field(pattern=r"^[ou]([01345]5)?$")
    both: Literal["by", "bn"]
    guess: tuple[Annotated[int, Field(ge=0, le=15)], Annotated[int, Field(ge=0, le=15)]]


class BattleIn(BattlePicks):
    match_id: str = Field(max_length=200)
    rivals: list[UUID] = Field(min_length=1, max_length=MAX_RIVALS)
    total: float  # suma kursów z ekranu; służy tylko do wykrycia, że się zmieniły


def save_picks(conn, battle_id, player_id, x: BattlePicks) -> bool:
    """Komplet typów gracza zaproszonego do bitwy. Typy można poprawiać do początku meczu."""
    return conn.execute("""update liga.battle_players set result = %s, goals = %s, both_score = %s, guess_home = %s, guess_away = %s, declined = false
                           where battle_id = %s and player_id = %s""", (x.result, x.goals, x.both, *x.guess, battle_id, player_id)).rowcount == 1


@app.get("/api/battles")
def my_battles(player: Player, conn: Db) -> dict:
    mine = battles.load(conn, player["id"], datetime.now(timezone.utc))
    return {"battles": with_reactions(conn, mine[:BATTLES_SHOWN], player["id"], "battle_id"), "record": battles.record(mine)}


@app.post("/api/battles", status_code=201)
def challenge(data: BattleIn, player: Player, conn: Db) -> dict:
    """Wyzwanie znajomych na jeden mecz, od razu z typami wyzywającego."""
    rivals = set(data.rivals)
    ok = conn.execute("""select count(*) as n from liga.friends where accepted_at is not null
                         and ((from_id = %(me)s and to_id = any(%(r)s)) or (to_id = %(me)s and from_id = any(%(r)s)))""",
                      {"me": player["id"], "r": list(rivals)}).fetchone()
    if ok["n"] != len(rivals):
        raise HTTPException(403, "Wyzwać możesz tylko znajomych.")
    m = conn.execute("select home, away, kickoff from liga.matches where id = %s", (data.match_id,)).fetchone()
    if not m:
        raise HTTPException(404, "Nie ma takiego meczu.")
    with rules():
        b = conn.execute("insert into liga.battles (match_id, created_by) values (%s, %s) on conflict do nothing returning id, odds",
                         (data.match_id, player["id"])).fetchone()
        if not b:
            raise HTTPException(409, "Masz już bitwę na ten mecz. Znajdziesz ją w zakładce Bitwy.")
        for pid in [player["id"], *rivals]:
            conn.execute("insert into liga.battle_players (battle_id, player_id) values (%s, %s)", (b["id"], pid))
        save_picks(conn, b["id"], player["id"], data)
        if abs(sum(float(b["odds"][s]) for s in (data.result, data.goals, data.both)) - data.total) > 0.005:
            raise HTTPException(409, "Kursy się zmieniły. Sprawdź typy i wyślij ponownie.")
        conn.commit()
    call = {"title": f"{player['nick']} wyzywa Cię na bitwę", "body": f"{m['home']} – {m['away']}, {m['kickoff'].astimezone(WARSAW):%d.%m, %H:%M}. Wytypuj przed meczem.",
            "page": "bitwy", "tag": f"bitwa-{b['id']}"}
    # niedostarczone wyzwanie wygasa z początkiem meczu
    push.send(conn, {r: call for r in rivals}, ttl=max(60, int((m["kickoff"] - datetime.now(timezone.utc)).total_seconds())))
    return {"id": b["id"]}


@app.put("/api/battles/{battle_id}", status_code=204)
def battle_picks(battle_id: UUID, data: BattlePicks, player: Player, conn: Db) -> None:
    with rules():
        if not save_picks(conn, battle_id, player["id"], data):
            raise HTTPException(404, "Nie bierzesz udziału w tej bitwie.")
        conn.commit()


@app.delete("/api/battles/{battle_id}", status_code=204)
def leave_battle(battle_id: UUID, player: Player, conn: Db) -> None:
    """Autor odwołuje całą bitwę, a pozostali tylko swój udział. Po rozpoczęciu meczu nie da się uciec."""
    with rules():
        if not conn.execute("delete from liga.battles where id = %s and created_by = %s", (battle_id, player["id"])).rowcount:
            if not conn.execute("""update liga.battle_players set declined = true, result = null, goals = null, both_score = null, guess_home = null, guess_away = null
                                   where battle_id = %s and player_id = %s""", (battle_id, player["id"])).rowcount:
                raise HTTPException(404, "Nie bierzesz udziału w tej bitwie.")
        conn.commit()


KEY64 = r"^[A-Za-z0-9_-]+=*$"


class Endpoint(BaseModel):
    endpoint: str = Field(max_length=1000)


class Device(Endpoint):
    p256dh: str = Field(pattern=KEY64, max_length=100)
    auth: str = Field(pattern=KEY64, max_length=40)

    @field_validator("endpoint")
    @classmethod
    def known_host(cls, v: str) -> str:
        if not push.HOSTS.match(v):
            raise ValueError("nieznany operator powiadomień")
        return v


@app.post("/api/devices", status_code=204)
def add_device(data: Device, player: Player, conn: Db) -> None:
    """Urządzenie należy do ostatnio zalogowanego na nim gracza."""
    conn.execute("""insert into liga.devices (endpoint, player_id, p256dh, auth) values (%s, %s, %s, %s) on conflict (endpoint)
                    do update set player_id = excluded.player_id, p256dh = excluded.p256dh, auth = excluded.auth, created_at = now()""",
                 (data.endpoint, player["id"], data.p256dh, data.auth))
    conn.execute("""delete from liga.devices where endpoint in
                    (select endpoint from liga.devices where player_id = %s order by created_at desc offset %s)""", (player["id"], MAX_DEVICES))
    conn.commit()


@app.delete("/api/devices", status_code=204)
def remove_device(data: Endpoint, player: Player, conn: Db) -> None:
    conn.execute("delete from liga.devices where endpoint = %s and player_id = %s", (data.endpoint, player["id"]))
    conn.commit()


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
    """Kupon to 1 punkt. O okresie decyduje jego ostatni mecz. Zwroty i kupony w grze się nie liczą."""
    since = period_start(period, datetime.now(WARSAW))
    rows = conn.execute(
        """select u.id, u.nick, u.club, u.is_model, count(p.id)::int as settled, coalesce(sum(p.profit), 0)::float as profit,
                  (sum(p.profit) / nullif(count(p.id), 0))::float as roi,
                  (avg((p.status = 'won')::int))::float as hit
           from liga.players u
           left join (select c.* from liga.coupons c where c.status in ('won', 'lost') and %s <=
                        (select max(m.kickoff) from liga.picks x join liga.matches m on m.id = x.match_id where x.coupon_id = c.id)
                     ) p on p.player_id = u.id
           group by u.id order by profit desc, settled desc, lower(u.nick)""", (since,)).fetchall()
    for r in rows:
        r["me"] = r["id"] == player["id"]
        r["roi_ranked"] = r["settled"] >= MIN_FOR_ROI
    return {"since": since.date().isoformat(), "min_for_roi": MIN_FOR_ROI, "players": rows}


@app.get("/api/health")
def health(conn: Db) -> dict:
    conn.execute("select 1")
    return {"ok": True}
