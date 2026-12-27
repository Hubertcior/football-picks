"""Statystyki, dane dla strony (JSON) i raport.md."""
import json
from datetime import datetime, timedelta

from . import config, store
from .selection import daily_coupon, SELECTIONS, suggest
from .stats import totals

STATUS = {"won": "wygrana", "lost": "przegrana", "void": "zwrot", None: "w grze"}


def stats(coupons: list[dict]) -> dict:
    """Zwroty liczymy osobno: nie wpływają na skuteczność ani ROI."""
    done = [c for c in coupons if c["status"] in ("won", "lost")]
    stake = sum(c["stake"] for c in done)
    profit = sum(c["payout"] - c["stake"] for c in done)
    won = sum(c["status"] == "won" for c in done)
    return {"total": len(coupons), "open": sum(c["status"] is None for c in coupons),
            "won": won, "lost": len(done) - won, "void": sum(c["status"] == "void" for c in coupons),
            "hit": won / len(done) if done else None, "profit": round(profit, 2),
            "roi": profit / stake if stake else None}


def build(coupons: list[dict], now: datetime, fixtures: int, remaining, warnings: list[str]) -> dict:
    today = now.astimezone(config.WARSAW).date()
    week_ago = (today - timedelta(days=6)).isoformat()
    groups = {"all": coupons, "single": [c for c in coupons if c["kind"] == "single"],
              "double": [c for c in coupons if c["kind"] == "double"]}
    daily = {}
    for c in coupons:
        if c["status"] in ("won", "lost"):
            daily[c["pick_date"]] = daily.get(c["pick_date"], 0) + c["payout"] - c["stake"]
    bankroll, value = [], config.START_BANKROLL
    for day in sorted(daily):
        value += daily[day]
        bankroll.append({"date": day, "value": round(value, 2)})
    view = [{"id": c["id"], "date": c["pick_date"], "kind": c["kind"], "stake": c["stake"], "odds": round(c["odds"], 2),
             "status": c["status"] or "open", "payout": c["payout"],
             "legs": [{"league": config.LEAGUES[x["league"]][1], "home": x["home"], "away": x["away"],
                       "kickoff": x["kickoff"], "market": SELECTIONS[x["selection"]][0],
                       "pick": SELECTIONS[x["selection"]][1], "odds": x["odds"], "source": x["source"],
                       "prob": round(x["model_prob"], 4), "market_prob": round(x["market_prob"], 4),
                       "status": x["status"] or "open", "score": x["score"]} for x in c["legs"]]} for c in coupons]
    return {"updated_at": now.isoformat(timespec="seconds"), "today": today.isoformat(), "fixtures": fixtures,
            "credits_left": remaining, "warnings": warnings, "start_bankroll": config.START_BANKROLL,
            "stats": {k: {"all_time": stats(g), "last_7": stats([c for c in g if c["pick_date"] >= week_ago])}
                      for k, g in groups.items()},
            "bankroll": bankroll, "coupons": view}


def _pct(x):
    return "–" if x is None else f"{100 * x:.1f}%".replace(".", ",")


def _legs(c):
    return " + ".join(f"{x['home']} – {x['away']}: {x['market']} {x['pick']} ({x['odds']:.2f})" for x in c["legs"])


def markdown(data: dict, now: datetime) -> str:
    out = ["# Raport typów", "", "**Kupony wirtualne.** To nie jest zachęta do gry.", "",
           f"Aktualizacja: {now.astimezone(config.WARSAW):%Y-%m-%d %H:%M}. Kuponów łącznie: {len(data['coupons'])}.", "",
           "## Dzisiejsze typy", ""]
    todays = [c for c in data["coupons"] if c["date"] == data["today"]]
    if todays:
        out += ["| Kupon | Typ | Kurs | Status |", "|---|---|---|---|"]
        out += [f"| {'single' if c['kind'] == 'single' else 'podwójny'} | {_legs(c)} | {c['odds']:.2f} | "
                f"{STATUS[None if c['status'] == 'open' else c['status']]} |" for c in todays]
    else:
        out.append("Brak meczów w najbliższej dobie." if not data["fixtures"]
                   else f"Sprawdzono meczów: {data['fixtures']}. Żaden kurs nie spełnił warunków.")
    out += ["", "## Wyniki", "", "| Grupa | Okres | Rozliczone | Skuteczność | Zysk | ROI |", "|---|---|---|---|---|---|"]
    for key, name in (("all", "Wszystkie"), ("single", "Single"), ("double", "Podwójne")):
        for period, label in (("last_7", "7 dni"), ("all_time", "od początku")):
            s = data["stats"][key][period]
            out.append(f"| {name} | {label} | {s['won'] + s['lost']} | {_pct(s['hit'])} | {s['profit']:.2f} zł | {_pct(s['roi'])} |")
    out += ["", "## Historia", ""]
    past = [c for c in data["coupons"] if c["date"] != data["today"]]
    if past:
        out += ["| Data | Typ | Kurs | Status | Wypłata |", "|---|---|---|---|---|"]
        out += [f"| {c['date']} | {_legs(c)} | {c['odds']:.2f} | {STATUS[None if c['status'] == 'open' else c['status']]} | "
                f"{'–' if c['payout'] is None else format(c['payout'], '.2f') + ' zł'} |" for c in past]
    else:
        out.append("Historia pojawi się po pierwszym dniu.")
    if data["warnings"]:
        out += ["", "## Ostrzeżenia", ""] + [f"- {w}" for w in data["warnings"]]
    return "\n".join(out) + "\n"


def export_night(db, now: datetime, remaining, warnings: list[str]) -> dict:
    """Po północy pokazujemy nadal wczorajsze kupony, bo nowe powstaną dopiero rano."""
    path = config.WEB_DATA / "data.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return export(db, now, old.get("fixtures", 0), old.get("credits_left") if remaining is None else remaining, warnings, old.get("today"))


def export(db, now: datetime, fixtures: int, remaining, warnings: list[str], today: str | None = None) -> dict:
    data = build(store.coupons(db), now, fixtures, remaining, warnings)
    data["today"] = today or data["today"]
    config.WEB_DATA.mkdir(parents=True, exist_ok=True)
    (config.WEB_DATA / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    config.REPORT_PATH.write_text(markdown(data, now), encoding="utf-8")
    return data


def export_results(hist, now: datetime) -> None:
    """Wyniki, z których przeglądarka rozlicza kupony użytkownika."""
    since = now.replace(tzinfo=None) - timedelta(days=config.RESULTS_DAYS)
    recent = hist[(hist.date >= since) & hist.hg.notna()]
    # na końcu kartki, rożne i faule, jeśli już są
    rows = [[r.league, r.date.date().isoformat(), r.home, r.away, int(r.hg), int(r.ag), *(totals(r) or {}).values()] for r in recent.itertuples()]
    text = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n"  # wiersz na mecz: małe zmiany w git
    (config.WEB_DATA / "results.json").write_text(text, encoding="utf-8")


def match_id(m: dict) -> str:
    return f"{m['league']}|{m['match_date']}|{m['home']}|{m['away']}"


def export_offers(matches: list[dict], waiting: int, fetched_at: str) -> None:
    """Mecze do obstawienia: oferta na 7 dni."""
    offers = [{"id": match_id(m), "league": m["league"],
               "league_name": config.LEAGUES[m["league"]][1], "home": m["home"], "away": m["away"],
               "kickoff": m["kickoff"], "date": m["match_date"], "best": suggest(m["probs"], m["price"]),
               "picks": {s: {"odds": m["price"][s], "prob": round(m["probs"][s], 4), "source": m["source"][s]}
                         for s in m["price"]}, "grid": m["grid"]} for m in sorted(matches, key=lambda m: (m["kickoff"], m["home"]))]
    data = {"fetched_at": fetched_at, "waiting": waiting, "matches": offers,
            "tax": {"threshold": config.TAX_THRESHOLD, "rate": config.TAX_RATE}, "void_after_days": config.VOID_AFTER_DAYS}
    (config.WEB_DATA / "offers.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def export_daily(matches: list[dict], now: datetime) -> list[dict]:
    """Kupon AI na dziś. Raz ułożony nie zmienia się do końca dnia."""
    path, today = config.WEB_DATA / "kupon.json", now.astimezone(config.WARSAW).date().isoformat()
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old["day"] == today and old["legs"]:
            return old["legs"]
    kick = lambda m: datetime.fromisoformat(m["kickoff"])
    playable = [m for m in matches if kick(m) > now + timedelta(minutes=15) and kick(m).astimezone(config.WARSAW).date().isoformat() == today]
    legs = [{"id": match_id(m), "league": m["league"], "home": m["home"], "away": m["away"], "date": m["match_date"], "kickoff": m["kickoff"],
             "sel": s, "odds": round(m["price"][s], 2), "prob": round(m["probs"][s], 4), "source": m["source"][s], "status": "open", "score": None}
            for m, s in sorted(daily_coupon(playable), key=lambda x: x[0]["kickoff"])]
    path.write_text(json.dumps({"day": today, "legs": legs}, ensure_ascii=False, indent=1), encoding="utf-8")
    return legs
