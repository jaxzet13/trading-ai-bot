"""Score every walk-forward model against the live ridge model on the SAME unseen days (Dec 2 2026).

    nice -n 19 python3 research/models_dec2/evaluate.py  -> results_models.json

Bets: edge.bets (first minute 4-13 where the side's predicted win prob beats ask + fee by THR=0.04; price 5-95c).
Universes: all9 (every coin, no hindsight), coinsel (coin trades on test day i only if its OOS day-t over test days
< i is >= 1.5, kept while >= 0.5; scored from test day 7 on), live3 (NEAR/BNB/SOL, chosen WITH hindsight, reference only).
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import common as C                 # noqa: E402
from common import E               # noqa: E402

LIVE3 = ["KXNEAR15M", "KXBNB15M", "KXSOL15M"]


def logit(q):
    q = np.clip(q, 1e-4, 1 - 1e-4)
    return np.log(q / (1 - q))


def universes(b, td):
    return {"all9": (b, td), "coinsel": (C.coin_select(b, td), td[7:]), "live3": (E._sub(b, np.isin(b["coin"], LIVE3)), td)}


def main():
    R = C.build()
    td = np.load(C.OUT / "_tdays.npy")
    P = {"ridge": np.load(C.OUT / "_p_ridge.npy")}
    for n in ("ridge_micro", "gbm_base", "gbm_micro", "gbm_coin"):
        f = C.OUT / f"_p_{n}.npy"
        if f.exists():
            P[n] = np.load(f)
    if "gbm_micro" in P:
        P["blend_ridge_gbm_micro"] = 1 / (1 + np.exp(-(0.5 * logit(P["ridge"]) + 0.5 * logit(P["gbm_micro"]))))
    ev = np.isin(R["day"], td) & (R["j"] >= E.START) & (R["j"] <= E.END) & np.isfinite(P["ridge"])
    out = {"test_days": [int(td[0]), int(td[-1]), int(len(td))], "logloss": {}, "models": {}}
    mkt = 1 / (1 + np.exp(-R["off"]))
    ll = lambda q: round(float(-(R["y"][ev] * np.log(np.clip(q[ev], 1e-4, 1)) + (1 - R["y"][ev]) * np.log(np.clip(1 - q[ev], 1e-4, 1))).mean()), 5)
    out["logloss"]["market"] = ll(mkt)
    base = {}
    for name, p in P.items():
        out["logloss"][name] = ll(p)
        b = E.bets(R, p, E.THR)
        res = {}
        for u, (bb, dd) in universes(b, td).items():
            r = C.evaluate(bb, dd)
            if name == "ridge":
                base[u] = (bb, dd)
            else:
                r.update(C.halves_vs(bb, base[u][0], dd))
            res[u] = r
        out["models"][name] = res
        print(name, out["logloss"][name])
        for u, r in res.items():
            print(f"   {u:8s} bets {r['bets']:5d} {r['cents_per_bet']:+6.2f}c t {r['t']:5.2f} halves {r['half1']:+7.2f}/{r['half2']:+7.2f}"
                  f" last10 {r['last10']:+6.2f} +1c {r['plus1c_total']:+7.2f} days+ {r['pct_days_pos']}% maxDD {r['max_dd']}"
                  f" PASS={r['passes']}" + (f" beats-ridge-both-halves={r['beats_both_halves']} ({r['diff_half1']:+.2f}/{r['diff_half2']:+.2f})" if 'beats_both_halves' in r else ""))
    print("logloss", out["logloss"])
    json.dump(out, open(C.OUT / "results_models.json", "w"), indent=1)


if __name__ == "__main__":
    main()
