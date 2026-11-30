"""Does a gradient-boosted model beat the live ridge edge model on unseen days? (Nov 30 2026)

Account holder: "Improve the 15 minute bot in any way you possibly can".
Same data, same walk-forward as the live model (fit on the ROLL_DAYS before each test day, refit every REFIT_DAYS), same
bets rule (E.bets: first qualifying minute per market, filled at the ask, Kalshi fee) and the 2c extra execution cost seen live.
Models: ridge (live), LightGBM on the same 21 features + minute + coin (starting from the market's own logit, so it learns
only the correction), and the average of the two in logit space.

    python3 research/edge_tune/gbm.py  -> research/edge_tune/gbm.json
"""
import json
import sys
import time

import numpy as np

sys.path.insert(0, ".")
from kalshi15m import edge as E                       # noqa: E402

import lightgbm as lgb                                # noqa: E402

COST = 0.02
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:5.0f}s]", *a, flush=True)


def gbm_walk(R, params, rounds):
    days = np.unique(R["day"])
    coins = sorted(set(R["coin"]))
    cidx = np.array([coins.index(c) for c in R["coin"]], float)
    F = np.column_stack([R["X"], R["j"].astype(float), cidx])
    p = np.full(len(R["y"]), np.nan)
    model = None
    for i, d in enumerate(days):
        if i < E.WARM_DAYS:
            continue
        if model is None or (i - E.WARM_DAYS) % E.REFIT_DAYS == 0:
            tr = (R["day"] < d) & (R["day"] >= d - E.ROLL_DAYS)
            ds = lgb.Dataset(F[tr], R["y"][tr], init_score=R["off"][tr], categorical_feature=[F.shape[1] - 1], free_raw_data=False)
            model = lgb.train(params, ds, num_boost_round=rounds)
            log(f"  fit for day {i}/{len(days)} on {int(tr.sum())} rows")
        te = R["day"] == d
        raw = model.predict(F[te], raw_score=True)
        p[te] = 1 / (1 + np.exp(-(R["off"][te] + raw)))
    return p


def score(R, p, live, days, thr):
    b = E.bets(R, p, thr)
    b = E._sub(b, np.isin(b["coin"], list(live)) & np.isin(b["day"], days))
    pn = b["pnl"] - COST
    dd = np.array([pn[b["day"] == d].sum() for d in days])
    h = len(dd) // 2
    return {"bets": int(len(pn)), "c_per_bet": round(100 * float(pn.mean()), 2), "usd_day": round(float(dd.mean()), 3),
            "t": round(E._t(dd), 2), "halves": [round(float(dd[:h].mean()), 3), round(float(dd[h:].mean()), 3)],
            "last10": round(float(dd[-10:].mean()), 3), "last5": round(float(dd[-5:].mean()), 3)}


def logloss(R, p, mask):
    q = np.clip(p[mask], 1e-4, 1 - 1e-4)
    y = R["y"][mask]
    return round(float(-(y * np.log(q) + (1 - y) * np.log(1 - q)).mean()), 5)


def main():
    R = E.rows(E.load_panels(log=lambda *a: None))
    live = set(json.load(open(E.MODEL))["live_coins"])
    log(f"{len(R['y'])} rows")
    pr, days = E.walk_predict(R)
    log("ridge done")
    params = {"objective": "binary", "learning_rate": 0.03, "num_leaves": 15, "min_data_in_leaf": 800, "feature_fraction": 0.8,
              "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 10.0, "verbose": -1, "num_threads": 4}
    pg = gbm_walk(R, params, 250)
    log("gbm done")
    lg = lambda q: np.log(np.clip(q, 1e-4, 1 - 1e-4) / (1 - np.clip(q, 1e-4, 1 - 1e-4)))
    pb = 1 / (1 + np.exp(-(0.5 * lg(pr) + 0.5 * lg(pg))))
    mask = np.isin(R["day"], days) & np.isfinite(pr) & np.isfinite(pg) & (R["j"] >= E.START) & (R["j"] <= E.END) & np.isin(R["coin"], list(live))
    off = 1 / (1 + np.exp(-R["off"]))
    res = {"days": int(len(days)), "logloss": {"market": logloss(R, off, mask), "ridge": logloss(R, pr, mask), "gbm": logloss(R, pg, mask),
                                             "blend": logloss(R, pb, mask)}}
    for name, p in (("ridge", pr), ("gbm", pg), ("blend", pb)):
        for thr in (0.04, 0.05, 0.06, 0.08):
            res[f"{name}_{thr}"] = s = score(R, p, live, days, thr)
            log(name, thr, s)
    log("logloss", res["logloss"])
    json.dump(res, open("research/edge_tune/gbm.json", "w"), indent=1)
    log("done")


if __name__ == "__main__":
    main()
