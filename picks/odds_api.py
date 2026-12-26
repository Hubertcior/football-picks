"""Bieżące kursy z The Odds API, z cache na dany dzień i ochroną limitu kredytów."""
import json
import os
from datetime import datetime, timedelta, timezone
from statistics import mean, median

import requests

from . import config

BASE = "https://api.the-odds-api.com/v4/sports"
BETCLIC = "betclic_fr"                      # jedyny Betclic dostępny w API (region eu)
EXCHANGES = {"betfair_ex_eu", "matchbook"}  # giełdy: kursy bez marży, inna skala


class OddsError(RuntimeError):
    """Komunikat nigdy nie zawiera adresu URL, bo jest w nim klucz."""


def load_env() -> None:
    path = config.ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and not name.strip().startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def _get(path: str, **params):
    key = os.environ.get("ODDS_API_KEY", "").strip()
    if not key:
        raise OddsError("brak ODDS_API_KEY")
    try:
        r = requests.get(f"{BASE}/{path}", params={"apiKey": key, **params}, timeout=30)
    except requests.RequestException as e:
        raise OddsError(f"błąd połączenia: {type(e).__name__}") from None
    if r.status_code != 200:
        raise OddsError(f"HTTP {r.status_code}")
    return r.json(), r.headers.get("x-requests-remaining")


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def in_window(kickoff: datetime, now: datetime, hours: int = config.WINDOW_HOURS) -> bool:
    """Tylko mecze, które się jeszcze nie zaczęły, z najbliższych godzin."""
    return now < kickoff <= now + timedelta(hours=hours)


def compact(event: dict) -> dict:
    """Z surowej odpowiedzi zostawia średnią rynku (cecha modelu) i cenę typu (Betclic lub mediana)."""
    books = {}
    for book in event["bookmakers"]:
        prices = {}
        for market in book["markets"]:
            for o in market["outcomes"]:
                if market["key"] == "h2h":
                    sel = {event["home_team"]: "h", event["away_team"]: "a", "Draw": "d"}.get(o["name"])
                elif market["key"] == "totals" and o.get("point") == 2.5:
                    sel = {"Over": "o", "Under": "u"}.get(o["name"])
                else:
                    continue
                if sel:
                    prices[sel] = float(o["price"])
        books[book["key"]] = prices
    average, price, source = {}, {}, {}
    for group in ("hda", "ou"):
        full = {k: p for k, p in books.items() if k not in EXCHANGES and all(s in p for s in group)}
        if not full:
            continue
        for s in group:
            average[s] = round(mean(p[s] for p in full.values()), 4)
            betclic = full.get(BETCLIC)
            price[s] = betclic[s] if betclic else round(median(p[s] for p in full.values()), 2)
            source[s] = "Betclic" if betclic else "mediana rynku"
    return {"home": event["home_team"], "away": event["away_team"], "kickoff": event["commence_time"],
            "average": average, "price": price, "source": source}


def fetch(now: datetime) -> dict:
    """Zwraca {leagues: {liga: [mecze]}, errors, remaining}. Ten sam dzień = cache, 0 kredytów."""
    today = now.astimezone(config.WARSAW).date().isoformat()
    cache = {"date": today, "hours": config.OFFER_HOURS, "leagues": {}, "remaining": None}
    if config.CACHE_PATH.exists():
        old = json.loads(config.CACHE_PATH.read_text(encoding="utf-8"))
        if old["date"] == today and old.get("hours") == config.OFFER_HOURS:
            cache = old
    errors = []
    for league, (sport, _) in config.LEAGUES.items():
        if league in cache["leagues"]:
            continue
        try:
            # lista meczów jest darmowa; za kursy płacimy tylko, gdy jest co typować
            events, left = _get(f"{sport}/events")
            if any(in_window(parse_time(e["commence_time"]), now, config.OFFER_HOURS) for e in events):
                events, left = _get(f"{sport}/odds", regions="eu", markets="h2h,totals", oddsFormat="decimal")
                cache["leagues"][league] = [compact(e) for e in events
                                            if in_window(parse_time(e["commence_time"]), now, config.OFFER_HOURS)]
            else:
                cache["leagues"][league] = []
            cache["remaining"] = int(float(left)) if left else cache["remaining"]
        except OddsError as e:
            errors.append(f"{league}: {e}")
    cache["fetched_at"] = cache.get("fetched_at") or now.astimezone(timezone.utc).isoformat(timespec="seconds")
    config.CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return cache | {"errors": errors}
