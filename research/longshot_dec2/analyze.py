"""Follow-up checks on search.py (run after it): research only, cached panels only.

    nice -n 19 python3 research/longshot_dec2/analyze.py  -> research/longshot_dec2/analysis.json

1. The pass test and its nulls split into two zones fixed by the band alone:
   NEAR-CERTAIN = bands that include 95-99c ((95,98), (98,100), (90,98), (80,98)); REST = every other band (1-30c,
   70-95c). In the near-certain zone a bet wins ~99% of the time, so many configs have NO losing day in the sample and
   a day-level t-stat is meaningless (zero variance -> t of 15-20); the sign-flip null cannot reproduce such streams.
2. Rare-event accounting of the near-certain zone (bet level): bets, losses, observed vs break-even loss rate, by period.
3. All near-certain passers pooled (one bet per market, OOS days): losses and P&L, versus the bare zone.
"""
import importlib.util
import json
import math
import pickle
import time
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
    res = {}
    bidx = (np.arange(NS_) % S.PER_COIN) // S.NW % S.NB
    near_b = [S.BANDS.index(b) for b in ((95, 98), (98, 100), (90, 98), (80, 98))]
    zones = {"near_certain_95_99c": np.isin(bidx, near_b), "rest_1_30c_and_70_95c": ~np.isin(bidx, near_b)}
    rng = np.random.default_rng(11)
    for zn, zm in zones.items():
        ids = np.nonzero(zm)[0]
        Sp, Sn = Mp[ids, E:], Mn[ids, E:]
        cand, npass = S.pass_test(Sp, Sn, units, full=True)
        passing = [c for c in cand if c["passes"]]
        for c in cand:
            c["id"] = int(ids[c["id"]])
            c["rule_text"] = S.fmt_cfg(S.decode(c["id"], units))
            c["rule"] = {k: v for k, v in S.decode(c["id"], units).items() if k not in ("ci", "si")}
        NSd = Sp.shape[1]
        tot_p = Sp.sum(1, dtype=np.float64)
        tot_n = np.maximum(Sn.sum(1, dtype=np.float64), 1)
        mpb = (tot_p / tot_n).astype(np.float32)[:, None]
        nulls = {"sign_flip": [], "demeaned_bootstrap": []}
        for r in range(S.NNULL):
            sg = rng.choice([-1.0, 1.0], NSd).astype(np.float32)
            nulls["sign_flip"].append(S.pass_test(Sp * sg[None, :], Sn, units, full=False)[1])
            perm = rng.integers(0, NSd, NSd)
            nulls["demeaned_bootstrap"].append(S.pass_test((Sp - Sn * mpb)[:, perm], Sn[:, perm], units, full=False)[1])
        for c in passing:
            st = S.stats(Mp[c["id"], :E], Mn[c["id"], :E])
            c["early_period"] = {k: st[k] for k in ("bets", "cents_per_bet", "t", "days_up")}
            di, mk, j, pn, cc = S.eval_cfg(c["id"], units, CD)
            o = di >= E + W
            c["oos_losses_unconditional"] = int((pn[o] < -0.5).sum())
            c["oos_bets_unconditional"] = int(o.sum())
            di, mk, j, pnr, cc = S.eval_cfg(c["id"], units, CD, "pnl_r")
            c["oos_cents_per_bet_rounded_fee"] = round(100 * float(pnr[o].mean()), 2) if o.any() else None
        res[zn] = {"configs": int(len(ids)), "n_pass": npass, "nulls": nulls,
                   "null_median": {k: float(np.median(v)) for k, v in nulls.items()},
                   "null_max": {k: int(np.max(v)) for k, v in nulls.items()},
                   "share_null_runs_ge_real": {k: float(np.mean(np.array(v) >= npass)) for k, v in nulls.items()},
                   "passing": passing, "top_chosen": cand[:20]}
        log(f"{zn}: {len(ids):,} configs, {npass} pass; sign-flip null median {np.median(nulls['sign_flip'])} "
            f"max {max(nulls['sign_flip'])}; demeaned bootstrap median {np.median(nulls['demeaned_bootstrap'])} "
            f"max {max(nulls['demeaned_bootstrap'])}")
        for c in passing:
            log(f"   PASS {c['rule_text']:58s} b {c['bets']} {c['cents_per_bet']:+.2f}c t {c['t']} up "
                f"{c['pct_days_up_of_days_with_bets']}% dd {c['max_drawdown']} +1c {c['with_1c_extra_cost']['cents_per_bet']} "
                f"early {c['early_period']} oos losses {c['oos_losses_unconditional']}/{c['oos_bets_unconditional']} "
                f"rounded-fee {c['oos_cents_per_bet_rounded_fee']}c")

    # 2. bet-level accounting of the near-certain zone (first minute 5-14 at the given side price, all coins)
    periods = {"early": (0, E), "warm": (E, E + W), "oos": (E + W, ND), "all": (0, ND)}
    rows = []
    for s, sname in ((0, "YES"), (1, "NO")):
        for lo, hi in ((95, 98), (98, 99), (99, 100)):
            for (a, b) in ((5, 9), (10, 14), (5, 14)):
                acc = {k: [0, 0, 0.0, 0.0] for k in periods}
                for c in coins:
                    cd = CD[c]
                    mask = S.side_band(cd, s, [(lo, hi)])
                    F, H = S.first_hits(mask, [(a, b)])
                    mk = np.nonzero(H[0, :, 0])[0]
                    j = F[0, mk, 0].astype(int)
                    pn = cd["pnl"][s][mk, j]
                    pr = cd["cents"][s][mk, j] / 100
                    di = cd["di"][mk]
                    for k, (p0, p1) in periods.items():
                        q = (di >= p0) & (di < p1)
                        acc[k][0] += int(q.sum())
                        acc[k][1] += int((pn[q] < -0.5).sum())
                        acc[k][2] += float(pn[q].sum())
                        acc[k][3] += float((1 - pr[q] - S.E.fee(pr[q])).sum())     # sum of break-even loss rates
                for k, (n, L, pnl, be) in acc.items():
                    if n == 0:
                        continue
                    lam = be      # expected losses if the loss rate were exactly break-even
                    # one-sided Poisson p-value of seeing <= L losses when lam expected
                    pv = min(1.0, sum(math.exp(-lam + i * math.log(lam) - math.lgamma(i + 1)) for i in range(L + 1))) if lam > 0 else 1.0
                    rows.append({"side": sname, "ask_c": f"{lo}-{hi - 1}", "minutes": f"{a}-{b}", "period": k, "bets": n,
                                 "losses": L, "breakeven_losses": round(lam, 1), "loss_rate_pct": round(100 * L / n, 2),
                                 "cents_per_bet": round(100 * pnl / n, 2),
                                 "cents_per_bet_plus1c": round(100 * pnl / n - 1, 2),
                                 "p_value_fewer_losses_than_breakeven": round(pv, 4)})
    res["near_certain_bet_level"] = rows
    for r in rows:
        if r["period"] in ("oos", "all") and r["minutes"] != "5-14":
            log(f"   {r['side']} {r['ask_c']}c min {r['minutes']} {r['period']:4s}: {r['bets']} bets {r['losses']} losses "
                f"(break-even {r['breakeven_losses']}) {r['cents_per_bet']:+.2f}c p {r['p_value_fewer_losses_than_breakeven']}")

    # 3. near-certain passers pooled (one bet per market, OOS days)
    pas = res["near_certain_95_99c"]["passing"]
    seen = {}
    for c in pas:
        di, mk, j, pn, cc = S.eval_cfg(c["id"], units, CD)
        for d_, m_, j_, p_, c_ in zip(di, mk, j, pn, cc):
            if d_ >= E + W:
                k = (c_, int(m_))
                if k not in seen or j_ < seen[k][0]:
                    seen[k] = (j_, p_, d_)
    if seen:
        pn = np.array([v[1] for v in seen.values()])
        dd = np.array([v[2] for v in seen.values()])
        daily = np.array([pn[dd == d].sum() for d in range(E + W, ND)])
        nb = np.array([(dd == d).sum() for d in range(E + W, ND)])
        st = S.stats(daily, nb)
        st["losses"] = int((pn < -0.5).sum())
        res["near_certain_passers_pooled_oos_note"] = ("in-sample in the sense that the pass list itself was chosen "
                                                       "using the OOS days; shown only as a description")
        res["near_certain_passers_pooled_oos"] = st
        log(f"near-certain passers pooled OOS: {st['bets']} bets, {st['losses']} losses, {st['cents_per_bet']:+.2f}c")
    (HERE / "analysis.json").write_text(json.dumps(res, indent=1, default=str))
    log("written analysis.json")


if __name__ == "__main__":
    main()
