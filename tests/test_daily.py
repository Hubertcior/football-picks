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
    for name in ("DB_PATH", "CACHE_PATH", "UNMAPPED_PATH", "REPORT_PATH", "SCORES_PATH"):
        monkeypatch.setattr(config, name, tmp_path / name)
    monkeypatch.setattr(config, "WEB_DATA", tmp_path / "web")
    monkeypatch.setattr(config, "FIRST_TRAIN_SEASON", 2023)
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
