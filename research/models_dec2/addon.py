"""One microstructure feature at a time added to the live ridge model, walk-forward, vs a placebo copy of the same
feature (values permuted across rows, so same distribution, no information). Dec 2 2026.

    nice -n 19 python3 research/models_dec2/addon.py  -> results_addon.json

A feature 'passes' if ridge+feature (thr 0.04, one bet per market) passes the full bar AND beats plain ridge on the
same unseen days in both halves (universe all9; live3 = NEAR/BNB/SOL reported too, hindsight).
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import common as C                 # noqa: E402
from common import E               # noqa: E402
from models import schedule        # noqa: E402

LIVE3 = ["KXNEAR15M", "KXBNB15M", "KXSOL15M"]
SIGNED = ["dspr1", "dmid1", "dmid3", "lag1", "lag3", "gap1", "open_mid", "kl1", "kl3", "klag1", "btc60", "btc240",
          "ask_dip", "bid_pop"]
INTER = ["spread", "stale", "lvol", "lvol3", "fav"]          # unsigned: enter as feature x dl
TIME = ["hour"]                                                # hsin + hcos together


def walk(R, extra):
    p = np.full(len(R["y"]), np.nan)
    bc = None
    for d, refit, tr, te in schedule(R):
        if refit or bc is None:
            mu, sd = np.nanmean(extra[tr], 0), np.nanstd(extra[tr], 0) + 1e-9
            mk = lambda m: np.column_stack([R["X"][m], np.clip(np.nan_to_num((extra[m] - mu) / sd), -4, 4)])
            _, bc = E.fit_all(mk(tr), R["y"][tr], R["off"][tr], R["coin"][tr])
        for c, b in bc.items():
            m = te & (R["coin"] == c)
            p[m] = E.prob(R["off"][m], mk(m), b)
    return p


def main():
    R = C.build()
    td = np.load(C.OUT / "_tdays.npy")
    pr = np.load(C.OUT / "_p_ridge.npy")
    br = E.bets(R, pr)
    base = {"all9": br, "live3": E._sub(br, np.isin(br["coin"], LIVE3))}
    dl = R["X"][:, E.FEATURES.index("dl")]
    col = lambda n: R["M"][:, C.MICRO.index(n)].astype(float)
    rng = np.random.default_rng(99)
    out, counts = {}, {"real": {"all9": 0, "live3": 0}, "placebo": {"all9": 0, "live3": 0}}
    for f in SIGNED + INTER + TIME:
        if f in SIGNED:
            ex = col(f)[:, None]
        elif f in INTER:
            ex = (col(f) * dl)[:, None]
        else:
            ex = np.column_stack([col("hsin"), col("hcos")])
        for kind in ("real", "placebo"):
            e = ex if kind == "real" else ex[rng.permutation(len(ex))]
            p = walk(R, e)
            b = E.bets(R, p)
            res = {}
            for u in ("all9", "live3"):
                bb = b if u == "all9" else E._sub(b, np.isin(b["coin"], LIVE3))
                r = C.evaluate(bb, td)
                r.update(C.halves_vs(bb, base[u], td))
                r["genuine"] = r["passes"] and r["beats_both_halves"]
                counts[kind][u] += r["genuine"]
                res[u] = r
            out[f"{f}:{kind}"] = res
            a, l = res["all9"], res["live3"]
            C.log(f"{f:9s} {kind:7s} all9 {a['cents_per_bet']:+.2f}c t {a['t']} vs-ridge {a['diff_half1']:+.2f}/{a['diff_half2']:+.2f} "
                  f"G={a['genuine']} | live3 {l['cents_per_bet']:+.2f}c t {l['t']} vs-ridge {l['diff_half1']:+.2f}/{l['diff_half2']:+.2f} G={l['genuine']}")
    out["counts"] = counts
    C.log("counts", counts)
    json.dump(out, open(C.OUT / "results_addon.json", "w"), indent=1)


if __name__ == "__main__":
    main()
