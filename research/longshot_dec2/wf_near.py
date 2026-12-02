"""Walk-forward check of the near-certain (95-99c) zone, the only zone with formal passers in search.py.

The pass list itself uses the OOS days (halves, last-10, t on chosen days), so pooling the passers is in-sample.
The honest deployable version: on each OOS day, pool the near-zone configs chosen from EARLIER days only
(top-K by prior day-level t, or every config with prior t >= 3 / >= 5), one bet per market, score that day.
Also the simplest pre-specified rule with no selection at all: buy YES at 98-99c, any coin, first minute 5-14.

    nice -n 19 python3 research/longshot_dec2/wf_near.py -> research/longshot_dec2/wf_near.json
"""
import importlib.util
import json
import math
import pickle
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ls_search", HERE / "search.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
log = S.log


def main():
    pan = pickle.load(open(S.CACHE, "rb"))
    coins = list(pan)
    allday = np.concatenate([pan[c]["open_ts"] // 86400 for c in coins])
    ud, cnt = np.unique(allday, return_counts=True)
    days = ud[cnt >= 0.9 * np.median(cnt)]
    ND = len(days)
    dpos = {int(d): i for i, d in enumerate(days)}
    base = {}
    for c in ("KXBTC15M", "KXETH15M"):
        P = pan[c]["P"]
        v = np.asarray(P["vol1m"], float)
        base[c] = {"ots": pan[c]["open_ts"], "own1": np.asarray(P["r1"], float) / v,
                   "own3": np.asarray(P["r3"], float) / (v * math.sqrt(3))}
    CD = {c: S.make_cd(c, pan[c], np.array([dpos.get(int(x), -1) for x in pan[c]["open_ts"] // 86400]), base)
          for c in coins}
    del pan
    units = coins + ["ALL"]
    NS_ = S.PER_COIN * len(units)
    Mp = np.zeros((NS_, ND), np.float32)
    Mn = np.zeros((NS_, ND), np.int16)
    for i, c in enumerate(coins):
        p_, n_ = S.score_coin(CD[c], ND)
        Mp[i * S.PER_COIN:(i + 1) * S.PER_COIN], Mn[i * S.PER_COIN:(i + 1) * S.PER_COIN] = p_, n_
        Mp[9 * S.PER_COIN:] += p_
        Mn[9 * S.PER_COIN:] += n_
    log("matrices built")
    E, W = S.EARLY, S.WARM
    bidx = (np.arange(NS_) % S.PER_COIN) // S.NW % S.NB
    near_b = [S.BANDS.index(b) for b in ((95, 98), (98, 100), (90, 98), (80, 98))]
    ids = np.nonzero(np.isin(bidx, near_b))[0]
    Sp, Sn = Mp[ids, E:].astype(np.float64), Mn[ids, E:].astype(np.float64)
    NSd = Sp.shape[1]
    procs = {"top1": 1, "top5": 5, "top10": 10, "top50": 50, "t>=3": 3.0, "t>=5": 5.0}
    out = {k: {"pn": [], "pr": [], "day": []} for k in procs}
    cache = {}
    s1, s2, nn = np.zeros(len(ids)), np.zeros(len(ids)), np.zeros(len(ids))
    for i in range(NSd):
        if i >= W:
            t = S.prior_t(s1, s2, nn, i)
            for k, K in procs.items():
                if isinstance(K, int):
                    ch = np.argpartition(-t, K)[:K]
                else:
                    ch = np.nonzero(t >= K)[0]
                ch = ch[np.isfinite(t[ch])]
                ch = ch[np.argsort(-t[ch])]
                best = {}
                for r, li in enumerate(ch):
                    cid = int(ids[li])
                    if cid not in cache:
                        a = S.eval_cfg(cid, units, CD)
                        b = S.eval_cfg(cid, units, CD, "pnl_r")
                        cache[cid] = (a[0], a[1], a[2], a[3], a[4], b[3])
                    di, mk, j, pn, cc, pr = cache[cid]
                    q = np.nonzero(di == i + E)[0]
                    for x in q:
                        key = (cc[x], int(mk[x]))
                        if key not in best or (j[x], r) < best[key][0]:
                            best[key] = ((j[x], r), pn[x], pr[x])
                for v in best.values():
                    out[k]["pn"].append(v[1])
                    out[k]["pr"].append(v[2])
                    out[k]["day"].append(i - W)
        s1 += Sp[:, i]
        s2 += Sp[:, i] ** 2
        nn += Sn[:, i]
    nd = NSd - W
    res = {"oos_days": nd, "configs_in_zone": int(len(ids))}

    def card(pn, pr, day):
        pn, pr, day = np.array(pn), np.array(pr), np.array(day, int)
        daily = np.bincount(day, weights=pn, minlength=nd) if len(pn) else np.zeros(nd)
        nb = np.bincount(day, minlength=nd) if len(pn) else np.zeros(nd)
        st = S.stats(daily, nb)
        st["losses"] = int((pn < -0.5).sum())
        st1 = S.stats(daily, nb, 0.01)
        st["plus1c"] = {k: st1[k] for k in ("cents_per_bet", "pnl", "t")}
        st["rounded_fee_cents_per_bet"] = round(100 * float(pr.mean()), 2) if len(pr) else None
        return st
    for k in procs:
        st = card(**out[k])
        res[k] = st
        log(f"  WF near {k:6s} {st['bets']:5d} bets {st['losses']:3d} losses {st['cents_per_bet']:+.2f}c t {st['t']:.2f} "
            f"halves {st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} last10 {st['last10_usd']:+.2f} "
            f"up {st['pct_days_up_of_days_with_bets']}% dd {st['max_drawdown']} +1c {st['plus1c']['cents_per_bet']:+.2f}c "
            f"roundedfee {st['rounded_fee_cents_per_bet']}c")
    # pre-specified bare rule: YES at 98-99c, any coin, first minute 5-14 (one bet per market)
    pn, pr, day = [], [], []
    for c in coins:
        cd = CD[c]
        F, H = S.first_hits(S.side_band(cd, 0, [(98, 100)]), [(5, 14)])
        mk = np.nonzero(H[0, :, 0])[0]
        j = F[0, mk, 0].astype(int)
        di = cd["di"][mk]
        o = di >= E + W
        pn += list(cd["pnl"][0][mk[o], j[o]])
        pr += list(cd["pnl_r"][0][mk[o], j[o]])
        day += list(di[o] - E - W)
    st = card(pn, pr, day)
    res["bare_YES_98_99c_min5_14_all_coins"] = st
    log(f"  bare YES 98-99c min 5-14: {st['bets']} bets {st['losses']} losses {st['cents_per_bet']:+.2f}c t {st['t']} "
        f"halves {st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} up {st['pct_days_up_of_days_with_bets']}% "
        f"dd {st['max_drawdown']} +1c {st['plus1c']['cents_per_bet']:+.2f}c roundedfee {st['rounded_fee_cents_per_bet']}c")
    (HERE / "wf_near.json").write_text(json.dumps(res, indent=1, default=str))
    log("written wf_near.json")


if __name__ == "__main__":
    main()
