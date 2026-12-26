import numpy as np
import pytest

from picks import dixon_coles
from picks.backtest import summarize
from picks.selection import best_pick, leg_status, make_coupons, payout, suggest


def pick(name, edge=1.1):
    return {"home": name, "edge": edge, "odds": 2.0, "prob": edge / 2, "sel": "h"}


def test_przewaga_musi_byc_wieksza_niz_105():
    assert best_pick({"h": .525}, {"h": 2.0}) is None       # dokładnie 1.05
    assert best_pick({"h": .53}, {"h": 2.0})["sel"] == "h"


@pytest.mark.parametrize("odds,ok", [(1.79, False), (1.8, True), (2.2, True), (2.21, False)])
def test_zakres_kursu(odds, ok):
    assert (best_pick({"h": .9}, {"h": odds}) is not None) == ok


def test_jeden_typ_na_mecz_najlepszy():
    assert best_pick({"h": .55, "o": .6}, {"h": 2.0, "o": 2.0})["sel"] == "o"


def test_limit_i_brak_dobijania():
    assert make_coupons([]) == []
    assert len(make_coupons([pick("A")])) == 1
    coupons = make_coupons([pick(f"T{i:02}", 1.1 + i / 100) for i in range(20)])
    assert len(coupons) == 10
    doubles = [c for c in coupons if len(c) == 2]
    assert len(doubles) == 3 and all(a["home"] != b["home"] for a, b in doubles)


def test_wyniki_typow():
    assert [leg_status(s, 2, 1) for s in "hdaou"] == ["won", "lost", "lost", "won", "lost"]
    assert [leg_status(s, 1, 1) for s in "hdaou"] == ["lost", "won", "lost", "lost", "won"]


def test_wyplaty():
    assert payout(100, [("won", 2.0)]) == ("won", 200)
    assert payout(100, [("won", 2.0), ("won", 2.1)]) == ("won", 420)
    assert payout(100, [("won", 2.0), ("lost", 2.0)]) == ("lost", 0)
    assert payout(100, [("won", 2.0), ("void", 2.0)]) == ("won", 200)
    assert payout(100, [("void", 2.0)]) == ("void", 100)


def test_podatek_tylko_powyzej_2280():
    assert payout(100, [("won", 22.8)])[1] == 2280
    assert payout(100, [("won", 23.0)])[1] == 2070


def test_metryki_backtestu():
    s = summarize([{"stake": 100, "payout": p} for p in (200, 0, 0, 200)])
    assert (s["n"], s["hit"], s["roi"], s["drawdown"]) == (4, .5, 0, 200)


def test_dixon_coles_odtwarza_sile_druzyn():
    rng = np.random.default_rng(0)
    teams = np.array(["slaba", "srednia", "mocna"])
    h = rng.integers(0, 3, 3000)
    a = (h + rng.integers(1, 3, 3000)) % 3
    s = np.array([-.4, 0, .4])
    fit = dixon_coles.fit(teams[h], teams[a], rng.poisson(np.exp(.3 + s[h] - s[a])).astype(float),
                          rng.poisson(np.exp(.1 + s[a] - s[h])).astype(float), np.zeros(3000))
    p = fit.probs("mocna", "slaba")
    assert p[0] > .7 and sum(p[:3]) == pytest.approx(1) and 0 < p[3] < 1
    assert fit.home == pytest.approx(.2, abs=.08)


def test_podpowiedz_pomija_oczywistego_faworyta():
    probs = {"h": .8, "d": .12, "a": .08, "o": .6, "u": .4}
    assert suggest(probs, {"h": 1.2, "d": 7, "a": 12, "o": 1.6, "u": 2.3}) == "o"
    assert suggest(probs, {"h": 1.55, "d": 7, "a": 12, "o": 1.6, "u": 2.3}) == "h"


def test_kupon_dnia():
    from picks.selection import daily_coupon
    m = lambda **p: {"price": {k: v[0] for k, v in p.items()}, "probs": {k: v[1] for k, v in p.items()}}
    pick = lambda *ms: [(ms.index(x), s) for x, s in daily_coupon(list(ms))]
    single = m(h=(1.95, .50), o=(1.4, .70))
    assert pick(single) == [(0, "h")]                                        # typy z jednego meczu się nie łączą
    assert pick(single, m(a=(1.4, .75))) == [(0, "o"), (1, "a")]             # 1.96 z szansą 52,5% bije singla
    assert pick(m(h=(1.1, .9)), m(h=(1.8, .55))) == [(1, "h")]               # szerszy zakres, bez groszowego kursu
    assert daily_coupon([]) == [] and pick(m(h=(1.2, .8), a=(9., .1))) == []


def test_dodatkowe_typy_sa_zgodne_z_modelem():
    import numpy as np
    from picks import goals
    from picks.selection import leg_status
    base = {"h": .45, "d": .27, "a": .28, "o": .52, "u": .48}
    grid = goals.score_grid(base)                                            # rozkład wyników odtwarza model
    p = goals.probabilities(base, grid)
    assert p["hd"] == pytest.approx(.72) and p["by"] + p["bn"] == pytest.approx(1)
    assert p["o05"] > p["o15"] > base["o"] > p["o35"] > p["o45"] > p["o55"] > 0
    assert sum(grid[h, a] for h in range(11) for a in range(11) if h > a) == pytest.approx(.45, abs=1e-3)
    assert sum(grid[h, a] for h in range(11) for a in range(11) if h + a > 2.5) == pytest.approx(.52, abs=1e-3)
    m = goals.extend({"probs": base, "price": {"h": 2.1, "d": 3.4, "a": 3.6, "o": 1.9, "u": 1.95}, "source": {}})
    assert m["price"]["hd"] == pytest.approx(1 / (1 / 2.1 + 1 / 3.4), abs=.01)
    assert m["price"]["by"] == pytest.approx(1 / (1.06 * p["by"]), abs=.01) and m["source"]["by"] == "kurs modelu"
    small = {tuple(map(int, k.split(":"))): v for k, v in m["grid"].items()}   # skrócony rozkład daje te same szanse
    assert len(small) < 30 and sum(small.values()) == pytest.approx(1, abs=1e-4)
    for sels in (["h"], ["by"], ["o55"], ["u05"], ["h", "o"], ["d", "by", "u35"], ["da", "bn", "o15"]):
        chance = lambda cells: sum(v for (h, a), v in cells if all(leg_status(s, h, a) == "won" for s in sels))
        assert chance(small.items()) == pytest.approx(chance(np.ndenumerate(grid)), abs=1e-4), sels
    assert m["price"]["h"] == 2.1 and min(m["price"].values()) >= 1.03


def test_rozliczanie_dodatkowych_typow():
    from picks.selection import leg_status
    won = lambda h, a: {s for s in ("o05", "u05", "o15", "u15", "o35", "u35", "hd", "da", "ha", "by", "bn") if leg_status(s, h, a) == "won"}
    assert won(0, 0) == {"u05", "u15", "u35", "hd", "da", "bn"}
    assert won(2, 0) == {"o05", "o15", "u35", "hd", "ha", "bn"}
    assert won(1, 3) == {"o05", "o15", "o35", "da", "ha", "by"}


def test_kartki_rozne_i_faule_czekaja_na_statystyki():
    from picks.selection import daily_coupon, leg_status
    from picks.stats import totals
    seen = {"k": 5, "r": 9, "f": 24}
    assert leg_status("ko45", 1, 0) is None                                  # wynik jest, statystyk jeszcze nie ma
    assert [leg_status(s, 1, 0, seen) for s in ("ko45", "ku45", "ro95", "ru95", "fo235")] == ["won", "lost", "lost", "won", "won"]
    row = lambda **kw: type("R", (), kw)
    assert totals(row(hg=1, ag=0)) is None
    assert totals(row(kh=2., ka=3., rh=4., ra=5., fh=10., fa=float("nan"))) is None
    assert totals(row(kh=2., ka=3., rh=4., ra=5., fh=10., fa=14.)) == seen
    m = {"price": {"ko45": 2.0, "h": 1.9}, "probs": {"ko45": .99, "h": .5}}
    assert [s for _, s in daily_coupon([m])] == ["h"]                        # kupon dnia musi rozliczyć się w nocy
