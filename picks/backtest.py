"""Walk-forward na 3 ostatnich pełnych sezonach."""
import json
from datetime import date

import numpy as np
import pandas as pd

from . import config, features, goals, history
from .model import VARIANTS, Models, is_over, monday, outcome, usable
from .selection import best_pick, daily_coupon, leg_status, make_coupons, payout


def summarize(coupons: list[dict]) -> dict:
    """coupons: słowniki ze stake i payout, w kolejności rozliczenia."""
    if not coupons:
        return {"n": 0, "hit": None, "profit": 0.0, "roi": None, "drawdown": 0.0, "roi_ci": None}
    pnl = np.array([c["payout"] - c["stake"] for c in coupons])
    stake = sum(c["stake"] for c in coupons)
    curve = np.concatenate([[0], np.cumsum(pnl)])
    rng = np.random.default_rng(0)
    boot = rng.choice(pnl, (2000, len(pnl))).sum(axis=1) / stake
    return {"n": len(pnl), "hit": float(np.mean(pnl > 0)), "profit": round(float(pnl.sum()), 2),
            "roi": float(pnl.sum() / stake), "drawdown": round(float((np.maximum.accumulate(curve) - curve).max()), 2),
            "roi_ci": [float(q) for q in np.quantile(boot, [.025, .975])]}


def quality(df: pd.DataFrame, p: pd.DataFrame) -> dict:
    y, over = outcome(df), is_over(df)
    p3 = p[["p_h", "p_d", "p_a"]].to_numpy()
    po = np.clip(p.p_o.to_numpy(), 1e-9, 1 - 1e-9)
    hit = p3[np.arange(len(y)), y]
    return {"accuracy": float((p3.argmax(1) == y).mean()),
            "logloss_1x2": float(-np.log(np.clip(hit, 1e-9, 1)).mean()),
            "brier_1x2": float(((p3 - np.eye(3)[y]) ** 2).sum(1).mean()),
            "logloss_ou": float(-np.log(np.where(over == 1, po, 1 - po)).mean()),
            "brier_ou": float(((po - over) ** 2).mean())}


def simulate(df: pd.DataFrame, p: pd.DataFrame) -> dict:
    singles, doubles = [], []
    data = df.join(p)
    for _, day in data.groupby("date", sort=True):
        picks = []
        for r in day.to_dict("records"):
            best = best_pick({k: r[f"p_{k}"] for k in "hdaou"}, {k: r[f"odds_{k}"] for k in "hdaou"})
            if best:
                picks.append(best | {"home": r["home"], "status": leg_status(best["sel"], r["hg"], r["ag"])})
        for legs in make_coupons(picks):
            _, paid = payout(config.STAKE, [(x["status"], x["odds"]) for x in legs])
            (singles if len(legs) == 1 else doubles).append({"stake": config.STAKE, "payout": paid})
    return {"singles": summarize(singles), "doubles": summarize(doubles)}


def daily_coupons(df: pd.DataFrame, p: pd.DataFrame) -> dict:
    """Jeden kupon dziennie o kursie około 2.0, tak jak konto Model w lidze."""
    bets = []
    for _, day in df.join(p).groupby("date", sort=True):
        legs = daily_coupon([goals.extend(r | {"price": {k: r[f"odds_{k}"] for k in "hdaou"}, "probs": {k: r[f"p_{k}"] for k in "hdaou"}, "source": {}})
                             for r in day.to_dict("records")])
        if legs:
            paid = payout(config.STAKE, [(leg_status(s, m["hg"], m["ag"]), m["price"][s]) for m, s in legs])[1]
            bets.append({"stake": config.STAKE, "payout": paid})
    return summarize(bets)


def bet_everything(df: pd.DataFrame) -> dict:
    """Punkt odniesienia: stawianie każdego kursu 1.8-2.2 bez żadnego modelu."""
    bets = [{"stake": config.STAKE, "payout": payout(config.STAKE, [(leg_status(k, r["hg"], r["ag"]), r[f"odds_{k}"])])[1]}
            for r in df.sort_values("date").to_dict("records") for k in "hdaou"
            if config.MIN_ODDS <= r[f"odds_{k}"] <= config.MAX_ODDS]
    return summarize(bets)


def calibration(df, p) -> list[dict]:
    prob = np.concatenate([p.p_h, p.p_d, p.p_a])
    hit = np.concatenate([outcome(df) == k for k in range(3)])
    bins = np.minimum((prob * 10).astype(int), 9)
    return [{"p": float(prob[bins == b].mean()), "actual": float(hit[bins == b].mean()), "n": int((bins == b).sum())}
            for b in range(10) if (bins == b).sum() >= 30]


def run(today: date) -> dict:
    current = config.season_of(today)
    seasons = list(range(current - config.BACKTEST_SEASONS, current))
    feats = features.build(history.load())
    tests, preds = [], {v: [] for v in VARIANTS}
    for season in seasons:
        test = feats[(feats.season == season) & usable(feats)]
        models = Models(feats[feats.season <= season], season)
        assert max(models.train_max_date, models.cal_max_date) < test.date.min(), "wyciek: dane z przyszłości"
        tests.append(test)
        weeks = {v: [] for v in VARIANTS}
        for start, week in test.groupby(monday(test.date)):  # jak na żywo: co tydzień nauka na tym, co już rozegrano
            if models.learn(start):
                assert models.learned_max_date < week.date.min(), "wyciek: dane z przyszłości"
            for v in VARIANTS:
                weeks[v].append(models.predict(week, v))
        for v in VARIANTS:
            preds[v].append(pd.concat(weeks[v]).loc[test.index])
    df = pd.concat(tests)
    result = {"generated_at": today.isoformat(), "seasons": [f"{s}/{(s + 1) % 100:02d}" for s in seasons],
              "matches": len(df), "variants": [], "bet_everything": bet_everything(df)}
    for v, name in VARIANTS.items():
        p = pd.concat(preds[v])
        result["variants"].append({"key": v, "name": name, "quality": quality(df, p), **simulate(df, p)})
        if v == "final":
            result["daily"] = daily_coupons(df, p)
            result["calibration"] = calibration(df, p)
            result["by_season"] = [{"season": n, "quality": quality(t, q), **simulate(t, q)}
                                   for n, t, q in zip(result["seasons"], tests, preds[v])]
    config.WEB_DATA.mkdir(parents=True, exist_ok=True)
    (config.WEB_DATA / "backtest.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def print_table(result: dict) -> None:
    pct = lambda x: "-" if x is None else f"{100 * x:.1f}%"
    print(f"Sezony {', '.join(result['seasons'])}, meczów: {result['matches']}")
    rows = [(x["name"], x["quality"], x["singles"], x["doubles"]) for x in result["variants"]]
    for name, q, s, d in rows:
        print(f"{name:18} traf. {pct(q['accuracy'])} | 1X2 LL {q['logloss_1x2']:.4f} Brier {q['brier_1x2']:.4f}"
              f" | 2.5 LL {q['logloss_ou']:.4f} Brier {q['brier_ou']:.4f}")
        for label, c in (("single", s), ("podwójne", d)):
            ci = "" if not c["roi_ci"] else f" [{pct(c['roi_ci'][0])}, {pct(c['roi_ci'][1])}]"
            print(f"    {label:9} n={c['n']:5} skut. {pct(c['hit'])} ROI {pct(c['roi'])}{ci} obsunięcie {c['drawdown']:.0f} zł")
    d = result["daily"]
    print(f"Kupon dnia (kurs ok. 2.0): n={d['n']} skut. {pct(d['hit'])} ROI {pct(d['roi'])} [{pct(d['roi_ci'][0])}, {pct(d['roi_ci'][1])}]")
    b = result["bet_everything"]
    print(f"Wszystkie kursy 1.8-2.2 bez modelu: n={b['n']} ROI {pct(b['roi'])}")
