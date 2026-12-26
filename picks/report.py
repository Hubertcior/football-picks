"""Statystyki, dane dla strony (JSON) i raport.md."""
import json
from datetime import datetime, timedelta

from . import config, store
from .selection import SELECTIONS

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


def export(db, now: datetime, fixtures: int, remaining, warnings: list[str]) -> dict:
    data = build(store.coupons(db), now, fixtures, remaining, warnings)
    config.WEB_DATA.mkdir(parents=True, exist_ok=True)
    (config.WEB_DATA / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    config.REPORT_PATH.write_text(markdown(data, now), encoding="utf-8")
    return data
