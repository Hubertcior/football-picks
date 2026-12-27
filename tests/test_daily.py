"""Cały przebieg bez internetu: typowanie, idempotencja, rozliczenie, brak meczów, błędy API."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
import requests

from conftest import synthetic
from picks import config, daily, history, odds_api, stats, store
from picks.settle import leg_result

NOW = datetime(2026, 9, 1, 7, tzinfo=timezone.utc)


def event(home, away, hours=8, price=2.1):
    p = {"h": price, "d": 3.4, "a": 3.6, "o": 1.9, "u": 1.95}
    return {"home": home, "away": away, "kickoff": (NOW + timedelta(hours=hours)).isoformat(),
            "average": {"h": 2.1, "d": 3.4, "a": 3.6, "o": 1.9, "u": 1.95}, "price": p, "source": dict.fromkeys(p, "Betclic")}


@pytest.fixture()
def world(tmp_path, monkeypatch):
    hist = synthetic()
    hist = hist[hist.date < "2026-09-01"]
    state = {"hist": hist, "events": [], "errors": []}
    for name in ("DB_PATH", "CACHE_PATH", "UNMAPPED_PATH", "REPORT_PATH", "SCORES_PATH", "WAITING_PATH", "PAID_PATH", "ODDS_LOG_PATH"):
        monkeypatch.setattr(config, name, tmp_path / name)
    monkeypatch.setattr(config, "WEB_DATA", tmp_path / "web")
    monkeypatch.setattr(config, "FIRST_TRAIN_SEASON", 2023)
    monkeypatch.setattr(odds_api, "load_env", lambda: None)               # żadnych prawdziwych kluczy w testach
    monkeypatch.delenv("FOOTBALL_DATA_KEY", raising=False)
    monkeypatch.setattr(stats, "MIN_TRAIN", 50)
    monkeypatch.setattr(history, "download", lambda today: {"E0"})
    monkeypatch.setattr(history, "load", lambda: state["hist"].copy())
    monkeypatch.setattr(odds_api, "fetch", lambda now: {"leagues": {"E0": state["events"]}, "errors": state["errors"], "remaining": 400,
                                                         "fetched_at": now.isoformat()})
    # przewaga na zawołanie: model daje 60% na gospodarza
    real = daily.Models

    class Sure(real):
        def predict(self, df, variant="final"):
            return super().predict(df).assign(p_h=.6, p_o=.4, p_u=.4)
    monkeypatch.setattr(daily, "Models", Sure)
    state["offers"] = lambda: json.loads((tmp_path / "web" / "offers.json").read_text(encoding="utf-8"))
    state["results"] = lambda: json.loads((tmp_path / "web" / "results.json").read_text(encoding="utf-8"))
    state["json"] = lambda: json.loads((tmp_path / "web" / "data.json").read_text(encoding="utf-8"))
    return state


def test_brak_meczow_nie_jest_bledem(world):
    assert daily.run(NOW) == 0
    assert world["json"]()["coupons"] == []
    assert "Brak meczów" in config.REPORT_PATH.read_text(encoding="utf-8")


def test_pelny_cykl(world):
    world["events"] = [event("E07", "E00"), event("E06", "E01"), event("E05", "E02", hours=-1), event("Nieznani", "E03")]
    assert daily.run(NOW) == 0
    data = world["json"]()
    assert [c["kind"] for c in data["coupons"]] == ["single", "single", "double"]  # rozpoczęty i nieznany pominięte
    assert any("Nieznani" in w for w in data["warnings"])
    assert "Nieznani" in config.UNMAPPED_PATH.read_text(encoding="utf-8")

    daily.run(NOW + timedelta(hours=1))                      # drugi przebieg tego dnia
    assert world["json"]()["coupons"] == data["coupons"]

    won = {"league": "E0", "season": 2026, "date": pd.Timestamp("2026-09-01"), "home": "E07", "away": "E00", "hg": 2., "ag": 0.}
    world["hist"] = pd.concat([world["hist"], pd.DataFrame([won, won | {"home": "E06", "away": "E01", "hg": 0.}])], ignore_index=True)
    world["events"] = []
    daily.run(NOW + timedelta(days=1))
    data = world["json"]()
    assert sorted(c["status"] for c in data["coupons"]) == ["lost", "lost", "won"]
    s = data["stats"]["all"]["all_time"]
    assert s["profit"] == -90 and s["roi"] == pytest.approx(-.3)
    assert data["bankroll"] == [{"date": "2026-09-01", "value": 9910.0}]


def test_mecz_juz_wytypowany_nie_wraca_nastepnego_dnia(world):
    world["events"] = [event("E07", "E00", hours=25)]
    daily.run(NOW)
    daily.run(NOW + timedelta(days=1))
    assert len(world["json"]()["coupons"]) == 1


def test_blad_api_daje_kod_1_ale_zapisuje_strone(world):
    world["errors"] = ["E0: HTTP 401"]
    assert daily.run(NOW) == 1
    assert "HTTP 401" in world["json"]()["warnings"][0]


def test_typow_nie_da_sie_zmienic(world):
    world["events"] = [event("E07", "E00")]
    daily.run(NOW)
    db = store.connect()
    for sql in ("UPDATE coupons SET odds=9", "DELETE FROM coupons", "UPDATE legs SET odds=9", "DELETE FROM legs",
                "INSERT OR REPLACE INTO legs SELECT * FROM legs"):
        with pytest.raises(sqlite3.IntegrityError, match="nie wolno"):
            db.execute(sql)


def test_rozliczenie_przelozonego_i_opoznionego():
    leg = {"league": "E0", "home": "A", "away": "B", "match_date": "2026-09-01", "selection": "h"}
    row = lambda d: pd.DataFrame([{"league": "E0", "home": "A", "away": "B", "date": pd.Timestamp(d), "hg": 1., "ag": 0.}])
    assert leg_result(leg, row("2026-09-02"), NOW) == ("won", "1:0")
    assert leg_result(leg, row("2025-09-01"), NOW) is None              # wynik z poprzedniego sezonu
    assert leg_result(leg, row("2026-09-20"), NOW + timedelta(days=20)) == ("void", None)
    assert leg_result(leg, row("2025-09-01"), NOW + timedelta(days=31)) == ("void", None)


def test_kompresja_prawdziwej_odpowiedzi(sample):
    c = odds_api.compact(sample[0])
    assert set(c["average"]) == set(c["price"]) == set("hdaou")
    betclic = next(b for b in sample[0]["bookmakers"] if b["key"] == "betclic_fr")
    prices = {o["name"]: o["price"] for m in betclic["markets"] if m["key"] == "h2h" for o in m["outcomes"]}
    assert c["source"]["o"] == "mediana rynku"                       # Betclic nie podaje tu goli
    assert c["price"]["h"] == prices[sample[0]["home_team"]] and c["source"]["h"] == "Betclic"
    for b in sample[0]["bookmakers"]:
        for m in b["markets"]:
            if m["key"] == "totals":
                for o in m["outcomes"]:
                    o["point"] = 3.5
    assert "o" not in odds_api.compact(sample[0])["price"]               # inna linia niż 2.5 odpada


def test_cache_i_oszczedzanie_kredytow(tmp_path, monkeypatch, sample):
    monkeypatch.setattr(config, "CACHE_PATH", tmp_path / "cache.json")
    calls = []

    def fake(path, **params):
        calls.append(path)
        return (sample if "epl" in path else []), "480"
    monkeypatch.setattr(odds_api, "_get", fake)
    now = odds_api.parse_time(sample[-1]["commence_time"]) - timedelta(hours=1)
    first = odds_api.fetch(now)
    assert [c for c in calls if c.endswith("/odds")] == ["soccer_epl/odds"]  # płatne tylko tam, gdzie są mecze
    assert first["leagues"]["E0"]
    n = len(calls)
    odds_api.fetch(now)
    assert len(calls) == n


def test_klucz_nie_wycieka_w_bledach(monkeypatch):
    monkeypatch.setenv("ODDS_API_KEY", "TAJNY")

    def boom(url, params, timeout):
        raise requests.ConnectionError(f"{url}?apiKey={params['apiKey']}")
    monkeypatch.setattr(requests, "get", boom)
    with pytest.raises(odds_api.OddsError) as e:
        odds_api._get("soccer_epl/events")
    assert "TAJNY" not in str(e.value) and e.value.__cause__ is None


def test_oferta_na_7_dni_nie_zmienia_typow_modelu(world):
    world["events"] = [event("E07", "E00"), event("E06", "E01", hours=100), event("E05", "E02", hours=170)]
    daily.run(NOW)
    offers = world["offers"]()
    assert [m["home"] for m in offers["matches"]] == ["E07", "E06"]      # trzeci jest za ponad 7 dni
    assert len(world["json"]()["coupons"]) == 1                          # model typuje tylko najbliższą dobę
    assert world["json"]()["fixtures"] == 1
    m = offers["matches"][0]
    assert set(m["picks"]) >= set("hdaou") | {"hd", "o15", "by", "ko45", "ru95", "fo235"} and m["best"] == "h"
    assert world["results"]()[-1][0] == "E0"


def test_dziennik_kursow(world):
    import csv
    read = lambda: list(csv.DictReader(config.ODDS_LOG_PATH.open(encoding="utf-8")))
    world["events"] = [event("E07", "E00", hours=30), event("E06", "E01", hours=50)]
    del world["events"][1]["average"]["o"], world["events"][1]["price"]["o"]                 # brak linii goli: puste pole
    daily.run(NOW)
    daily.run(NOW + timedelta(hours=1))                                                     # drugi przebieg tego dnia
    rows = read()
    assert [(r["day"], r["home"], r["date"]) for r in rows] == [("2026-09-01", "E07", "2026-09-02"), ("2026-09-01", "E06", "2026-09-03")]
    assert (rows[0]["avg_h"], rows[0]["price_h"], rows[0]["source"]) == ("2.1", "2.1", "Betclic") and rows[1]["avg_o"] == rows[1]["price_o"] == ""
    world["events"][0]["price"]["h"] = 2.3
    daily.run(NOW + timedelta(days=1))                                                      # następny dzień: nowe kursy, stare zostają
    assert [r["price_h"] for r in read() if r["home"] == "E07"] == ["2.1", "2.3"]


def test_mecz_bez_linii_goli_czeka(world):
    e = event("E07", "E00")
    for part in ("average", "price", "source"):
        e[part] = {k: v for k, v in e[part].items() if k in "hda"}
    world["events"] = [e]
    daily.run(NOW)
    assert world["offers"]()["matches"] == [] and world["offers"]()["waiting"] == 1


def test_stary_cache_z_krotszym_oknem_jest_pomijany(tmp_path, monkeypatch):
    path = tmp_path / "cache.json"
    path.write_text(json.dumps({"date": "2026-09-01", "leagues": {"E0": []}, "remaining": 1}), encoding="utf-8")
    monkeypatch.setattr(config, "CACHE_PATH", path)
    calls = []
    monkeypatch.setattr(odds_api, "_get", lambda p, **k: (calls.append(p) or [], "480"))
    odds_api.fetch(NOW)
    assert len(calls) == 5


def result(home, away, hg, ag, done=True):
    return {"home_team": home, "away_team": away, "commence_time": (NOW + timedelta(hours=8)).isoformat(), "completed": done,
            "scores": [{"name": away, "score": str(ag)}, {"name": home, "score": str(hg)}]}


def test_nocne_rozliczenie(world, monkeypatch):
    calls, events = [], [result("E07", "E00", 2, 0), result("E06", "E01", 0, 0, done=False)]
    monkeypatch.setattr(odds_api, "_get", lambda p, **k: (calls.append(p) or events, "300"))
    world["events"] = [event("E07", "E00"), event("E06", "E01")]
    daily.run(NOW)
    midnight = NOW + timedelta(hours=16)
    assert daily.night(midnight) == 0
    data = world["json"]()
    assert {c["legs"][0]["home"]: c["status"] for c in data["coupons"] if c["kind"] == "single"} == {"E07": "won", "E06": "open"}
    assert data["today"] == "2026-09-01" and data["fixtures"] == 2 and data["credits_left"] == 300
    assert ["E0", "2026-09-01", "E07", "E00", 2, 0] in world["results"]()
    assert calls == ["soccer_epl/scores"]                                # jedno zapytanie na ligę

    events[1] = result("E06", "E01", 1, 0)
    daily.night(midnight + timedelta(minutes=30))
    assert {c["status"] for c in world["json"]()["coupons"]} == {"won"}
    daily.night(midnight + timedelta(hours=1))
    assert len(calls) == 2                                               # nic nie czeka, więc nie płacimy


def test_football_data_ma_pierwszenstwo(world):
    from picks import scores
    config.SCORES_PATH.write_text('[["E0", "2026-09-01", "E07", "E00", 5, 5], ["E0", "2026-09-01", "E06", "E01", 1, 1]]', encoding="utf-8")
    row = {"league": "E0", "season": 2026, "date": pd.Timestamp("2026-09-01"), "home": "E07", "away": "E00", "hg": 2., "ag": 0.}
    merged = scores.with_scores(pd.concat([world["hist"], pd.DataFrame([row])], ignore_index=True))
    day = merged[merged.date == "2026-09-01"]
    assert sorted(zip(day.home, day.hg)) == [("E06", 1), ("E07", 2)]


def test_blad_wynikow_nie_blokuje_strony(world, monkeypatch):
    world["events"] = [event("E07", "E00")]
    daily.run(NOW)
    def boom(p, **k):
        raise odds_api.OddsError("HTTP 500")
    monkeypatch.setattr(odds_api, "_get", boom)
    assert daily.night(NOW + timedelta(hours=16)) == 1
    assert "HTTP 500" in world["json"]()["warnings"][0]


def test_kupon_ai_jest_na_dzis_i_nie_zmienia_sie(world, tmp_path):
    read = lambda: json.loads((tmp_path / "web" / "kupon.json").read_text(encoding="utf-8"))
    daily.run(NOW)
    assert read() == {"day": "2026-09-01", "legs": []}
    world["events"] = [event("E07", "E00"), event("E06", "E01", hours=20)]   # drugi mecz jest już 2 września w Polsce
    daily.run(NOW)
    first = read()
    assert [x["id"] for x in first["legs"]] == ["E0|2026-09-01|E07|E00"]
    world["events"] = [event("E07", "E00", price=1.95), event("E05", "E02")]
    daily.run(NOW + timedelta(hours=2))
    assert read() == first


# --- wyniki co godzinę z kilku źródeł ---
@pytest.fixture()
def feeds(world, monkeypatch):
    """Podstawione źródła: lista wyników albo wyjątek; calls pokazuje, kogo pytaliśmy."""
    from picks import sources
    state = {"org": [], "paid": [], "calls": [], "left": 400}

    def ask(name):
        def call(leagues, now):
            state["calls"].append(name)
            if isinstance(state[name], Exception):
                raise state[name]
            return state[name], state["left"] if name == "paid" else None
        return call
    monkeypatch.setattr(sources, "SOURCES", [("org", ask("org"), {"E0"}, True, False), ("paid", ask("paid"), {"E0"}, False, True)])
    world["events"] = [event("E07", "E00"), event("E06", "E01", hours=10)]
    daily.run(NOW)
    return state


def score(home, away, hg, ag, hours=8):
    return ("E0", NOW + timedelta(hours=hours), home, away, hg, ag)


def test_co_godzine_tylko_gdy_mecz_sie_skonczyl(world, feeds):
    assert daily.live(NOW + timedelta(hours=9)) is False and feeds["calls"] == []       # mecz trwa: żadnego zapytania
    feeds["org"] = [score("E07", "E00", 2, 0)]
    assert daily.live(NOW + timedelta(hours=10)) is True and feeds["calls"] == ["org"]
    assert ["E0", "2026-09-01", "E07", "E00", 2, 0] in world["results"]()
    assert {c["legs"][0]["home"]: c["status"] for c in world["json"]()["coupons"] if c["kind"] == "single"} == {"E07": "won", "E06": "open"}
    assert daily.live(NOW + timedelta(hours=11)) is False and len(feeds["calls"]) == 1  # drugi mecz jeszcze trwa


def test_odswiezenie_oferty_nie_gubi_rozpoczetych_meczow(world, feeds):
    for h in (8.5, 9):                                                                   # ręczne przebiegi w trakcie meczu
        world["events"] = [event("E06", "E01", hours=10)]
        daily.run(NOW + timedelta(hours=h))
    assert [m["home"] for m in world["offers"]()["matches"]] == ["E06"]                  # mecz E07 zniknął z oferty
    feeds["org"] = [score("E07", "E00", 2, 0)]
    assert daily.live(NOW + timedelta(hours=10)) is True
    assert ["E0", "2026-09-01", "E07", "E00", 2, 0] in world["results"]()
    daily.run(NOW + timedelta(hours=11))
    assert "E07" not in config.WAITING_PATH.read_text(encoding="utf-8")                  # ma wynik, więc już nie czeka


def test_kolejne_zrodlo_gdy_pierwsze_nie_dziala(world, feeds):
    feeds["org"], feeds["paid"] = odds_api.OddsError("HTTP 429"), [score("E07", "E00", 1, 0)]
    assert daily.live(NOW + timedelta(hours=10)) is True and feeds["calls"] == ["org", "paid"]
    feeds["org"] = [score("E06", "E01", 0, 0, 10)]
    assert daily.live(NOW + timedelta(hours=12)) is True and feeds["calls"][2:] == ["org"]  # znów od pierwszego


def test_platne_zrodlo_oszczednie(world, feeds):
    assert daily.live(NOW + timedelta(hours=10)) is False and feeds["calls"] == ["org"]  # darmowe odpowiedziało: czekamy
    feeds["paid"] = [score("E07", "E00", 1, 0)]
    assert daily.night(NOW + timedelta(hours=16)) == 0 and feeds["calls"][1:] == ["org", "paid"]  # w nocy pytamy dalej


def test_kredyty_zostaja_na_poranne_kursy(world, feeds):
    data = json.loads((config.WEB_DATA / "data.json").read_text(encoding="utf-8"))
    (config.WEB_DATA / "data.json").write_text(json.dumps(data | {"credits_left": 291}), encoding="utf-8")
    feeds["org"] = odds_api.OddsError("HTTP 429")
    assert daily.night(NOW + timedelta(hours=16)) == 1 and feeds["calls"] == ["org"]     # 2 września: 29 poranków po 10
    assert "poranne kursy" in world["json"]()["warnings"][0]


def test_platne_zrodlo_najwyzej_raz_na_godzine(world, feeds):
    feeds["org"], feeds["left"] = odds_api.OddsError("HTTP 429"), 398
    at = lambda minutes: daily.live(NOW + timedelta(hours=10, minutes=minutes))
    assert at(0) is True and world["json"]()["credits_left"] == 398                      # bez wyniku, ale stan kredytów zapisany
    feeds["left"] = 396
    assert at(20) is False and at(40) is False and feeds["calls"].count("paid") == 1     # darmowe pytamy dalej co 20 minut
    assert feeds["calls"].count("org") == 3
    assert at(59.9) is True and feeds["calls"].count("paid") == 2 and world["json"]()["credits_left"] == 396


def test_nieudane_platne_zapytanie_tez_sie_liczy(world, feeds):
    feeds["org"] = feeds["paid"] = odds_api.OddsError("HTTP 500")
    assert daily.live(NOW + timedelta(hours=10)) is True
    assert daily.live(NOW + timedelta(hours=10, minutes=20)) is False and feeds["calls"].count("paid") == 1


def test_zero_kredytow_widac_na_stronie(world, feeds):
    feeds["left"], feeds["paid"] = 0, [score("E07", "E00", 1, 0)]
    assert daily.night(NOW + timedelta(hours=16)) == 0 and world["json"]()["credits_left"] == 0


def test_nieznana_druzyna_jest_zglaszana_raz(world, feeds):
    feeds["org"] = [score("Nowy Klub", "E00", 1, 0)]
    for h in (10, 11):
        assert daily.live(NOW + timedelta(hours=h)) is False
    assert config.UNMAPPED_PATH.read_text(encoding="utf-8").count("E0: Nowy Klub") == 1


def test_odpowiedzi_zrodel_maja_ten_sam_zapis(monkeypatch):
    from picks import sources
    from picks.teams import map_team
    seen = {}

    class Reply:
        status_code = 200

        def __init__(self, data):
            self.data = data

        def json(self):
            return self.data

    def get(url, **k):
        seen[url] = k
        team = lambda n: {"name": n}
        if "football-data.org" in url:
            game = lambda status, h, a: {"competition": {"code": "BL1"}, "utcDate": "2026-09-01T18:30:00Z", "status": status, "homeTeam": team("FC Bayern München"),
                                         "awayTeam": team("1. FC Köln"), "score": {"fullTime": {"home": h, "away": a}}}
            return Reply({"matches": [game("FINISHED", 3, 1), game("IN_PLAY", 1, 1), game("POSTPONED", None, None)]})
        game = lambda done, day: {"matchDateTimeUTC": f"2026-{day}T18:30:00Z", "matchIsFinished": done, "team1": {"teamName": "FC Bayern München"}, "team2": {"teamName": "1. FC Köln"},
                                  "matchResults": [{"resultTypeID": 1, "pointsTeam1": 0, "pointsTeam2": 0}, {"resultTypeID": 2, "pointsTeam1": 3, "pointsTeam2": 1}]}
        return Reply([game(True, "09-01"), game(False, "09-01"), game(True, "08-20")])
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setenv("FOOTBALL_DATA_KEY", "tajny")
    now = datetime(2026, 9, 1, 21, tzinfo=timezone.utc)
    want = [("D1", datetime(2026, 9, 1, 18, 30, tzinfo=timezone.utc), "FC Bayern München", "1. FC Köln", 3, 1)]
    assert sources.football_data(["D1"], now)[0] == want == sources.openligadb(["D1"], now)[0]
    assert not any("tajny" in url for url in seen)
    assert [map_team("D1", n, {"Bayern Munich", "FC Koln"}) for n in want[0][2:4]] == ["Bayern Munich", "FC Koln"]
    monkeypatch.setattr(requests, "get", lambda *a, **k: type("R", (), {"status_code": 429}))
    with pytest.raises(sources.SourceError, match="HTTP 429"):
        sources.football_data(["D1"], now)


def test_nieaktualna_odpowiedz_jest_ponawiana(monkeypatch):
    from picks import sources
    now = datetime(2026, 9, 1, 21, tzinfo=timezone.utc)

    def game(home, status, goals=None, at="18:30"):
        return {"competition": {"code": "PL"}, "utcDate": f"2026-09-01T{at}:00Z", "status": status, "homeTeam": {"name": home},
                "awayTeam": {"name": "X"}, "score": {"fullTime": {"home": goals, "away": goals}}}
    old = [game("A", "TIMED"), game("B", "TIMED")]
    pauses = []
    monkeypatch.setattr(sources.time, "sleep", pauses.append)
    monkeypatch.setenv("FOOTBALL_DATA_KEY", "tajny")

    def ask(*replies):
        left, pauses[:] = list(replies), []

        def reply(url, **k):
            r = left.pop(0)
            if isinstance(r, Exception):
                raise r
            return {"matches": r}
        monkeypatch.setattr(sources, "_json", reply)
        found = {x[2]: x[4] for x in sources.football_data(["E0"], now)[0]}
        return found, len(replies) - len(left)
    assert ask(old, [game("A", "FINISHED", 1), game("B", "TIMED")], [game("A", "TIMED"), game("B", "FINISHED", 2)], old) == ({"A": 1, "B": 2}, 3)
    assert ask([game("A", "FINISHED", 1), game("B", "POSTPONED"), game("C", "IN_PLAY", 0, "20:00")], old) == ({"A": 1}, 1)  # nic nie czeka
    assert ask(*[old] * 6) == ({}, 6) and pauses == [sources.PAUSE] * 5                  # po 6 próbach czekamy do następnej godziny
    assert ask([game("A", "FINISHED", 1), game("B", "TIMED")], sources.SourceError("HTTP 429")) == ({"A": 1}, 2)
    with pytest.raises(sources.SourceError):
        ask(sources.SourceError("HTTP 403"))


def test_kazdy_klub_ma_nazwe_ze_zrodel_wynikow():
    import re
    from picks.teams import MAPPING, SCORE_NAMES, normalize
    kits = (config.ROOT / "docs" / "kits.js").read_text(encoding="utf-8")
    clubs = set(re.findall(r'"([^"]+)": \[', kits[kits.index("const LEAGUES"):kits.index("const CLUBS")]))
    ours = {v for lg in MAPPING for v in (MAPPING[lg] | SCORE_NAMES[lg]).values()}
    assert {c for c in clubs if c not in ours} == {"RB Leipzig", "Paris FC"}              # te dwa nazywają się wszędzie tak samo
