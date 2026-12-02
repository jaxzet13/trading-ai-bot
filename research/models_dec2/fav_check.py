"""Follow-up on the only add-on that beat every placebo copy in addon.py: fav x dl  (|mid - 0.5| times the spot
fair-value disagreement dl), plus open_mid (minute-1 mid - 0.5), the runner-up. Dec 2 2026.

    nice -n 19 python3 research/models_dec2/fav_check.py  -> results_fav.json

1. Null for "best of 20 features": N_NULL permuted copies (each a fresh random permutation of a random one of the 20
   add-on features) -> distribution of diff_t (daily pnl difference vs plain ridge) and of 'genuine' passes;
   compare the real best (fav) against the distribution of the MAX of 20 null draws.
2. The real fav model in full: thresholds 0.03/0.04/0.05, universes all9 / coinsel / live3, per coin, pooled
   coefficient of the fav term at every refit.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import common as C                 # noqa: E402
from common import E               # noqa: E402
from models import schedule        # noqa: E402
from addon import SIGNED, INTER, LIVE3   # noqa: E402

N_NULL = 60


def walk(R, extra, coefs=None):
    p = np.full(len(R["y"]), np.nan)
    bc = None
    for d, refit, tr, te in schedule(R):
        if refit or bc is None:
            mu, sd = np.nanmean(extra[tr], 0), np.nanstd(extra[tr], 0) + 1e-9
            mk = lambda m: np.column_stack([R["X"][m], np.clip(np.nan_to_num((extra[m] - mu) / sd), -4, 4)])
            bp, bc = E.fit_all(mk(tr), R["y"][tr], R["off"][tr], R["coin"][tr])
            if coefs is not None:
                coefs.append([int(d)] + [round(float(x), 4) for x in bp[len(E.FEATURES):]])
        for c, b in bc.items():
            m = te & (R["coin"] == c)
            p[m] = E.prob(R["off"][m], mk(m), b)
    return p


def main():
    R = C.build()
    td = np.load(C.OUT / "_tdays.npy")
    pr = np.load(C.OUT / "_p_ridge.npy")
    br = E.bets(R, pr)
    dl = R["X"][:, E.FEATURES.index("dl")]
    col = lambda n: R["M"][:, C.MICRO.index(n)].astype(float)
    feats = {f: col(f) for f in SIGNED}
    feats.update({f: col(f) * dl for f in INTER})
    out = {}
    # 2. real fav
    coefs = []
    pf = walk(R, feats["fav"][:, None], coefs)
    np.save(C.OUT / "_p_ridge_fav.npy", pf)
    out["fav_coef_by_refit"] = coefs
    for thr in (0.03, 0.04, 0.05):
        b = E.bets(R, pf, thr)
        b0 = E.bets(R, pr, thr)
        for u in ("all9", "coinsel", "live3"):
            if u == "all9":
                bb, z, dd = b, b0, td
            elif u == "live3":
                bb, z, dd = E._sub(b, np.isin(b["coin"], LIVE3)), E._sub(b0, np.isin(b0["coin"], LIVE3)), td
            else:
                bb, z, dd = C.coin_select(b, td), C.coin_select(b0, td), td[7:]
            r = C.evaluate(bb, dd)
            r.update(C.halves_vs(bb, z, dd))
            r["ridge_same_days"] = C.evaluate(z, dd)
            out[f"fav_thr{thr}_{u}"] = r
            print(f"thr {thr} {u:8s} fav: {r['bets']} bets {r['cents_per_bet']:+.2f}c t {r['t']} halves {r['half1']:+.2f}/{r['half2']:+.2f} "
                  f"last10 {r['last10']:+.2f} +1c {r['plus1c_total']:+.2f} days+ {r['pct_days_pos']}% maxDD {r['max_dd']} PASS {r['passes']} | "
                  f"ridge {r['ridge_same_days']['t']} ({r['ridge_same_days']['half1']:+.2f}/{r['ridge_same_days']['half2']:+.2f}) "
                  f"diff {r['diff_half1']:+.2f}/{r['diff_half2']:+.2f} beats {r['beats_both_halves']}", flush=True)
    b = E.bets(R, pf)
    out["fav_per_coin"] = {c: C.evaluate(E._sub(b, b["coin"] == c), td) for c in np.unique(R["coin"])}
    out["ridge_per_coin"] = {c: C.evaluate(E._sub(br, br["coin"] == c), td) for c in np.unique(R["coin"])}
    for c in out["fav_per_coin"]:
        print(f"   {c}: fav {out['fav_per_coin'][c]['cents_per_bet']:+.2f}c t {out['fav_per_coin'][c]['t']} | ridge "
              f"{out['ridge_per_coin'][c]['cents_per_bet']:+.2f}c t {out['ridge_per_coin'][c]['t']}")
    print("fav pooled coef by refit", coefs, flush=True)
    # 1. null
    rng = np.random.default_rng(2024)
    names = list(feats)
    null = []
    for k in range(N_NULL):
        f = names[rng.integers(len(names))]
        e = feats[f][rng.permutation(len(dl))][:, None]
        p = walk(R, e)
        bb = E.bets(R, p)
        r = C.evaluate(bb, td)
        r.update(C.halves_vs(bb, br, td))
        null.append({"feat": f, "diff_t": r["diff_t"], "tot": round(r["diff_half1"] + r["diff_half2"], 2),
                     "genuine": bool(r["passes"] and r["beats_both_halves"])})
        C.log(k, null[-1])
    dt = np.array([n["diff_t"] for n in null])
    mx = [dt[rng.choice(len(dt), 20, replace=False)].max() for _ in range(2000)]
    out["null"] = null
    out["null_summary"] = {"n": N_NULL, "diff_t_mean": round(float(dt.mean()), 2), "diff_t_sd": round(float(dt.std()), 2),
                           "frac_diff_t_ge_2.78": round(float((dt >= 2.78).mean()), 3),
                           "max_of_20_p95": round(float(np.percentile(mx, 95)), 2),
                           "p_max_of_20_ge_2.78": round(float((np.array(mx) >= 2.78).mean()), 3),
                           "genuine_rate": round(float(np.mean([n["genuine"] for n in null])), 3)}
    print("null", out["null_summary"])
    json.dump(out, open(C.OUT / "results_fav.json", "w"), indent=1)


if __name__ == "__main__":
    main()
