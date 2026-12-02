"""Filters on top of the live ridge edge model's walk-forward bets (Dec 2 2026): regime filters, model agreement,
meta-labelling. Every filter variable is known at the bet minute (or comes from strictly earlier days).

    nice -n 19 python3 research/models_dec2/filters.py  -> results_filters.json

A. Fixed filter grid (cut points fixed in advance, nothing fitted). A candidate "passes" if the FILTERED bets pass the
   whole bar (>=100 bets, day-t >= 2.5, both halves > 0, last 10 days >= 0, +1c > 0) AND beat the unfiltered bets in
   both halves. Placebo: the same grid where each candidate's keep/skip decision is replaced by a random keep mask with
   the same keep rate (PLACEBO_REPS repetitions); passers counted the same way.
B. Walk-forward selected filter: on test day i >= 10 apply the grid candidate with the best record (day-t of
   filtered-minus-unfiltered pnl) over test days < i (or no filter if none has t > 1); scored on days 10.. only.
C. Agreement (meta): keep a ridge bet only if a second walk-forward model (gbm_micro / ridge_micro) also gives the
   same side an edge >= a, a in {0, 0.02}.
D. Meta-label: a logistic model (offset logit(price)) trained on the ridge's own EARLIER out-of-sample bets
   (test days < i, needs >= 8 days) predicting whether the bet wins; keep only bets it also prices above cost.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import common as C                 # noqa: E402
from common import E               # noqa: E402

LIVE3 = ["KXNEAR15M", "KXBNB15M", "KXSOL15M"]
PLACEBO_REPS = 20
RNG = np.random.default_rng(12345)


def bets_idx(R, p, thr=E.THR):
    """Same as edge.bets but also returns the row index of each bet."""
    side, price, q, e = E.pick(p, R["ya"], R["yb"], thr)
    idx = np.nonzero((side != 0) & (R["j"] >= E.START) & (R["j"] <= E.END) & np.isfinite(p))[0]
    idx = idx[np.lexsort((R["j"][idx], R["ots"][idx], R["coin"][idx]))]
    key = np.char.add(R["coin"][idx], R["m"][idx].astype(str))
    _, first = np.unique(key, return_index=True)
    idx = idx[np.sort(first)]
    win = np.where(side[idx] == 1, R["y"][idx], 1 - R["y"][idx])
    return {"coin": R["coin"][idx], "ots": R["ots"][idx], "j": R["j"][idx], "side": side[idx], "price": price[idx],
            "q": q[idx], "edge": e[idx], "win": win, "pnl": win - price[idx] - E.fee(price[idx]), "day": R["day"][idx], "row": idx}


def M(R, n, rows):
    return R["M"][rows, C.MICRO.index(n)].astype(float)


def filter_vars(R, b, td):
    """name -> per-bet value (finite floats)."""
    r = b["row"]
    s = b["side"].astype(float)
    X = lambda f: R["X"][r, E.FEATURES.index(f)]
    v = {}
    v["abs_btc60"] = np.abs(np.nan_to_num(M(R, "btc60", r)))
    v["abs_btc240"] = np.abs(np.nan_to_num(M(R, "btc240", r)))
    v["btc60_with_bet"] = np.nan_to_num(M(R, "btc60", r)) * s           # BTC trend in the bet's direction
    v["btc240_with_bet"] = np.nan_to_num(M(R, "btc240", r)) * s
    v["own_r10_with_bet"] = X("r10z") * s
    v["prev_with_bet"] = X("prevz") * s
    v["dl_with_bet"] = X("dl") * s                                      # spot fair value agrees with the bet
    v["refz_with_bet"] = X("refz") * s
    v["spread"] = M(R, "spread", r)
    v["stale"] = M(R, "stale", r)
    v["lvol3"] = M(R, "lvol3", r)
    v["price"] = b["price"]
    v["minute"] = b["j"].astype(float)
    v["hour"] = ((b["ots"] % 86400) // 3600).astype(float)
    v["is_yes"] = (s > 0).astype(float)
    v["edge"] = b["edge"]
    v["gap1_with_bet"] = np.nan_to_num(M(R, "gap1", r)) * s
    v["lag1_with_bet"] = np.nan_to_num(M(R, "lag1", r)) * s
    v["dmid3_with_bet"] = np.nan_to_num(M(R, "dmid3", r)) * s
    # vol regime: this coin's 1-minute vol vs its own 240-minute vol
    # (vol1m / vol240 not in R directly; dl - dl240 proxies vol disagreement)
    v["volgap"] = X("dl") - X("dl240")
    # trailing model record (strictly earlier days): same coin last 3 days, all coins last 1 / 3 days
    days = np.unique(R["day"])
    allb_day = {d: b["pnl"][b["day"] == d].sum() for d in days}
    cb = {}
    for c in np.unique(b["coin"]):
        mk = b["coin"] == c
        cb[c] = {d: b["pnl"][mk & (b["day"] == d)].sum() for d in days}
    v["trail_all_1d"] = np.array([allb_day.get(d - 1, 0.0) for d in b["day"]])
    v["trail_all_3d"] = np.array([sum(allb_day.get(d - k, 0.0) for k in (1, 2, 3)) for d in b["day"]])
    v["trail_coin_3d"] = np.array([sum(cb[c].get(d - k, 0.0) for k in (1, 2, 3)) for c, d in zip(b["coin"], b["day"])])
    v["trail_coin_7d"] = np.array([sum(cb[c].get(d - k, 0.0) for k in range(1, 8)) for c, d in zip(b["coin"], b["day"])])
    return v


def grid(v):
    """-> list of (name, keep mask). Cut points: fixed quantile-free values per variable."""
    cuts = {"abs_btc60": [0.5, 1, 2], "abs_btc240": [0.5, 1, 2], "btc60_with_bet": [-1, 0, 1], "btc240_with_bet": [-1, 0, 1],
            "own_r10_with_bet": [-1, 0, 1], "prev_with_bet": [-1, 0, 1], "dl_with_bet": [-0.2, 0, 0.2],
            "refz_with_bet": [-1, 0, 1], "spread": [0.015, 0.025, 0.035], "stale": [0.5, 1.5], "lvol3": [2, 4, 6],
            "price": [0.2, 0.35, 0.5, 0.65, 0.8], "minute": [6.5, 9.5, 11.5], "is_yes": [0.5], "edge": [0.05, 0.06, 0.08],
            "gap1_with_bet": [-0.05, 0, 0.05], "lag1_with_bet": [-0.02, 0, 0.02], "dmid3_with_bet": [-0.03, 0, 0.03],
            "volgap": [-0.2, 0, 0.2], "trail_all_1d": [-2, 0, 2], "trail_all_3d": [-3, 0, 3], "trail_coin_3d": [-1, 0, 1],
            "trail_coin_7d": [-1, 0, 1]}
    out = []
    for n, cs in cuts.items():
        for c in cs:
            out.append((f"{n}<{c}", v[n] < c))
            out.append((f"{n}>={c}", v[n] >= c))
    for lo, hi in ((0, 4), (4, 8), (8, 12), (12, 16), (16, 20), (20, 24)):
        out.append((f"skip_hours{lo}-{hi}", ~((v["hour"] >= lo) & (v["hour"] < hi))))
    return out


def improves(bf, b, td):
    h = len(td) // 2
    a, z = C.day_pnl(bf, td), C.day_pnl(b, td)
    return a[:h].sum() > z[:h].sum() and a[h:].sum() > z[h:].sum()


def grid_test(b, td, name):
    v = filter_vars(R, b, td)
    G = grid(v)
    rows, npass = [], 0
    for n, keep in G:
        bf = E._sub(b, keep)
        r = C.evaluate(bf, td)
        r["improves_both_halves"] = improves(bf, b, td)
        r["keep_rate"] = round(float(keep.mean()), 3)
        r["filter"] = n
        r["genuine"] = r["passes"] and r["improves_both_halves"]
        npass += r["genuine"]
        rows.append(r)
    plac = []
    for rep in range(PLACEBO_REPS):
        k = 0
        for n, keep in G:
            rk = RNG.random(len(keep)) < keep.mean()
            bf = E._sub(b, rk)
            r = C.evaluate(bf, td)
            k += r["passes"] and improves(bf, b, td)
        plac.append(k)
    # walk-forward selected filter
    i0 = 10
    sel_keep = np.zeros(len(b["pnl"]), bool)
    picks = []
    base_dd = C.day_pnl(b, td)
    dd_f = [C.day_pnl(E._sub(b, keep), td) for _, keep in G]
    for i in range(i0, len(td)):
        best, bt = None, 1.0
        for g, (n, keep) in enumerate(G):
            t = E._t(dd_f[g][:i] - base_dd[:i])
            if t > bt:
                best, bt = g, t
        mk = b["day"] == td[i]
        sel_keep |= mk & (G[best][1] if best is not None else True)
        picks.append(G[best][0] if best is not None else "none")
    wf = C.evaluate(E._sub(b, sel_keep), td[i0:])
    wf.update(C.halves_vs(E._sub(b, sel_keep), b, td[i0:]))
    wf["unfiltered_same_days"] = C.evaluate(b, td[i0:])
    from collections import Counter
    wf["picks"] = Counter(picks).most_common(6)
    top = sorted([r for r in rows if r["genuine"]], key=lambda r: -r["t"])
    print(f"[{name}] grid {len(G)} candidates: genuine passers {npass}; placebo passers per rep {plac} "
          f"(mean {np.mean(plac):.1f}, max {max(plac)})")
    for r in top[:12]:
        print(f"    {r['filter']:28s} keep {r['keep_rate']:.2f} bets {r['bets']} {r['cents_per_bet']:+.2f}c t {r['t']} "
              f"halves {r['half1']:+.2f}/{r['half2']:+.2f} last10 {r['last10']:+.2f} days+ {r['pct_days_pos']}% maxDD {r['max_dd']}")
    print(f"    walk-forward selected: {wf['bets']} bets {wf['cents_per_bet']:+.2f}c t {wf['t']} halves {wf['half1']}/{wf['half2']} "
          f"vs unfiltered t {wf['unfiltered_same_days']['t']} ({wf['unfiltered_same_days']['half1']}/{wf['unfiltered_same_days']['half2']}); "
          f"beats both halves {wf['beats_both_halves']}; picks {wf['picks']}")
    return {"n_candidates": len(G), "genuine_passers": npass, "placebo_passers": plac, "top": top[:20], "walk_forward": wf}


def agreement(b, P2, td, name):
    out = {}
    r = b["row"]
    p2 = P2[r]
    side = b["side"]
    ya, yb = R["ya"][r], R["yb"][r]
    e2 = np.where(side == 1, p2 - ya - E.fee(ya), (1 - p2) - (1 - yb) - E.fee(1 - yb))
    for a in (0.0, 0.02):
        keep = np.isfinite(e2) & (e2 >= a)
        bf = E._sub(b, keep)
        res = C.evaluate(bf, td)
        res.update(C.halves_vs(bf, b, td))
        res["keep_rate"] = round(float(keep.mean()), 3)
        out[f"a={a}"] = res
        print(f"[{name}] agree a={a}: keep {res['keep_rate']} bets {res['bets']} {res['cents_per_bet']:+.2f}c t {res['t']} "
              f"halves {res['half1']:+.2f}/{res['half2']:+.2f} last10 {res['last10']:+.2f} +1c {res['plus1c_total']:+.2f} "
              f"days+ {res['pct_days_pos']}% maxDD {res['max_dd']} PASS {res['passes']} beats-unfiltered-both-halves {res['beats_both_halves']}")
    return out


def meta_label(b, td, name):
    r = b["row"]
    s = b["side"].astype(float)
    feats = np.column_stack([R["X"][r] * s[:, None], np.nan_to_num(R["M"][r].astype(float)) *
                             np.array([s if C.MICRO[k] not in ("spread", "stale", "lvol", "lvol3", "hsin", "hcos", "fav", "minute",
                                                                "ask_dip", "bid_pop") else np.ones_like(s)
                                       for k in range(len(C.MICRO))]).T, b["edge"], b["price"]])
    off = np.log(np.clip(b["price"], 1e-3, 1) / np.clip(1 - b["price"], 1e-3, 1))
    keep = np.zeros(len(s), bool)
    i0 = 8
    for i in range(i0, len(td)):
        tr = np.isin(b["day"], td[:i])
        te = b["day"] == td[i]
        mu, sd = feats[tr].mean(0), feats[tr].std(0) + 1e-9
        Z = lambda m: np.clip((feats[m] - mu) / sd, -4, 4)
        beta = E.fit(Z(tr), b["win"][tr], off[tr], lam=200.0)
        q = E.prob(off[te], Z(te), beta)
        keep[te] = q - b["price"][te] - E.fee(b["price"][te]) > 0
    bf = E._sub(b, keep)
    res = C.evaluate(bf, td[i0:])
    res.update(C.halves_vs(bf, b, td[i0:]))
    res["unfiltered_same_days"] = C.evaluate(b, td[i0:])
    print(f"[{name}] meta-label: bets {res['bets']} {res['cents_per_bet']:+.2f}c t {res['t']} halves {res['half1']:+.2f}/{res['half2']:+.2f} "
          f"last10 {res['last10']:+.2f} PASS {res['passes']} beats-unfiltered-both-halves {res['beats_both_halves']} "
          f"(unfiltered same days t {res['unfiltered_same_days']['t']})")
    return res


R = None


def main():
    global R
    R = C.build()
    td = np.load(C.OUT / "_tdays.npy")
    p = np.load(C.OUT / "_p_ridge.npy")
    b = bets_idx(R, p)
    b = E._sub(b, np.isin(b["day"], td))
    out = {}
    for u, bb in (("all9", b), ("live3_hindsight", E._sub(b, np.isin(b["coin"], LIVE3)))):
        out[u] = {"grid": grid_test(bb, td, u)}
        for m2 in ("gbm_micro", "ridge_micro", "gbm_base"):
            f = C.OUT / f"_p_{m2}.npy"
            if f.exists():
                out[u][f"agree_{m2}"] = agreement(bb, np.load(f), td, f"{u}/{m2}")
        out[u]["meta_label"] = meta_label(bb, td, u)
    json.dump(out, open(C.OUT / "results_filters.json", "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
