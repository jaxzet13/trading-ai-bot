"""Do any OTHER (coin, fair-value rule variant) add-ons earn money next to the live edge model on UNSEEN days?

Nov 30 2026. Research only: nothing here is read by the live bot.

Accounting (per 1 contract, taker at the ask of the first minute the rule fires, Kalshi fee edge.fee, prices
5-95c, one bet per market):
  * The live edge model (live coins NEAR/SOL/XRP, thr 0.04, minutes 4-13, walk-forward predictions from
    edge.walk_predict) is computed first. A rule's bet only counts in a market where that model has NO bet
    (on ZEC, DOGE, BTC, ETH, HYPE, BNB the model is not live, so every market counts).
  * Only the edge model's test days are used (the days it has walk-forward predictions for).
Selection (walk-forward, no peeking): for test day i >= WARM, every (coin, variant) is ranked by its day-level
t-stat over test days 0..i-1 (days without bets count as 0), among those with >= MIN_PRIOR prior bets.
Procedures: top-K by prior t (K = 1, 3, 5) and the fixed rule "prior t >= 2.5". The chosen variants' bets on day
i are pooled (one bet per market: earliest minute, then the better-ranked variant). Only day-i P&L is scored.
Grid: lab3's taker "hold" families that can run live (no BTC/ETH reference columns), a fixed random sample of
NPER configs per family (seed 0, the same configs on every coin), plus the two live rules' exact configs.

    nice -n 19 python3 research/fv_addons/test.py            # -> research/fv_addons/results.json
"""
import json
import math
import os
import pickle
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, ".")
from kalshi15m import edge as E          # noqa: E402
from kalshi15m import lab3               # noqa: E402

OUT = Path(__file__).resolve().parent
T0 = time.time()
NPER = int(os.environ.get("NPER", 300))
WARM, MIN_PRIOR, T_FIXED, KS = 14, 30, 2.5, (1, 3, 5)
LIVE_MODEL = ["KXNEAR15M", "KXSOL15M", "KXXRP15M"]
FAMS = ["fv_ref", "fv_t", "fv_emp", "fv_shape", "fv_vol", "fv_season", "fv_tau", "fv_drift", "fv_dyn", "fv_vreg",
        "fv_liq", "fv_lag", "fv_jump", "fv_session", "fv_prev"]
LIVE_RULES = {
    "fv_tau:KXZEC15M:10": ("fv_tau", "KXZEC15M", {"start": 3, "end": 11, "edge": 0.11, "band": "25-75", "tau_adj": 1.0, "vm": 1.0}),
    "fv_jump:KXSOL15M:2": ("fv_jump", "KXSOL15M", {"start": 5, "end": 12, "edge": 0.11, "band": "10-90", "jmode": ">1", "vm": 0.8}),
}
CACHE = os.environ.get("PANEL_CACHE")      # optional pickle of edge.load_panels() to save the 16 s load


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


class _Pan:
    def __init__(self, d):
        self.P, self.result, self.open_ts, self.ticker = d["P"], d["result"], d["open_ts"], d["ticker"]

    def __len__(self):
        return len(self.open_ts)


def tstat(dd):
    dd = np.asarray(dd, float)
    if len(dd) < 3:
        return 0.0
    s = dd.std(ddof=1)
    return float(dd.mean() / s * math.sqrt(len(dd))) if s > 0 else 0.0


def stats(dd, nb):
    """Daily P&L series + daily bet counts -> scorecard."""
    dd, nb = np.asarray(dd, float), np.asarray(nb, float)
    cum = np.cumsum(dd)
    h = len(dd) // 2
    n = nb.sum()
    return {"days": int(len(dd)), "bets": int(n), "bets_per_day": round(float(nb.mean()), 2),
            "cents_per_bet": round(100 * float(dd.sum() / n), 2) if n else 0.0,
            "usd_per_day": round(float(dd.mean()), 3), "pnl": round(float(dd.sum()), 2), "t": round(tstat(dd), 2),
            "days_up": int((dd > 0).sum()),
            "first_half_usd_day": round(float(dd[:h].mean()), 3), "second_half_usd_day": round(float(dd[h:].mean()), 3),
            "first_half_t": round(tstat(dd[:h]), 2), "second_half_t": round(tstat(dd[h:]), 2),
            "last10_usd": round(float(dd[-10:].sum()), 2), "last10_bets": int(nb[-10:].sum()),
            "max_drawdown": round(float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()), 2) if len(dd) else 0.0}


def rule_bets(ctx, fam, cfg, excl, dayidx):
    """-> (market idx, minute, pnl, test-day index) of one rule on one coin, add-on accounting."""
    y, n, _ = lab3.FAMILIES[fam]["fn"](ctx, cfg)
    side, minute = lab3.first(y, n)
    idx = np.nonzero((side != 0) & ~excl & (dayidx >= 0))[0]
    j = minute[idx] - 1
    yes = side[idx] == 1
    P = ctx.P
    price = np.where(yes, P["yes_ask"][idx, j], P["no_ask"][idx, j])
    ok = np.isfinite(price) & (price >= E.PMIN) & (price <= E.PMAX)
    idx, j, yes, price = idx[ok], j[ok], yes[ok], price[ok]
    win = ((ctx.result[idx] == 1) == yes).astype(float)
    return idx, j + 1, win - price - E.fee(price), dayidx[idx]


def main():
    res = {"settings": {"nper": NPER, "warm_days": WARM, "min_prior_bets": MIN_PRIOR, "t_fixed": T_FIXED, "ks": KS,
                        "live_model_coins": LIVE_MODEL, "thr": E.THR, "families": FAMS}}
    if CACHE and Path(CACHE).exists():
        pan = pickle.load(open(CACHE, "rb"))
    else:
        pan = E.load_panels(log=lambda *a: None)
        if CACHE:
            pickle.dump(pan, open(CACHE, "wb"), protocol=4)
    log("panels loaded")
    R = E.rows(pan)
    p, tdays = E.walk_predict(R, log=lambda *a: None)
    mb = E.bets(R, p)
    mb = E._sub(mb, np.isin(mb["coin"], LIVE_MODEL))
    model = E.summary(mb, tdays)
    res["edge_model_live_coins"] = model
    res["test_days"] = [time.strftime("%Y-%m-%d", time.gmtime(int(tdays[0]) * 86400)),
                        time.strftime("%Y-%m-%d", time.gmtime(int(tdays[-1]) * 86400)), int(len(tdays))]
    log(f"edge model (N/S/X) on {len(tdays)} test days: {model['per_day']}/day {model['cents_per_bet']:+.2f}c "
        f"${model['usd_per_day']:+.2f}/day t {model['t']}")
    # markets where the live model bets (R["m"] indexes the coin's panel)
    # bets() drops the market index, so recompute the markets it bets in with the same filter
    model_mkts = {c: set() for c in pan}
    side, _, _, _ = E.pick(p, R["ya"], R["yb"], E.THR)
    hit = (side != 0) & (R["j"] >= E.START) & (R["j"] <= E.END) & np.isfinite(p) & np.isin(R["coin"], LIVE_MODEL)
    for c in LIVE_MODEL:
        model_mkts[c] = set(np.unique(R["m"][hit & (R["coin"] == c)]).tolist())
    nm = sum(len(v) for v in model_mkts.values())
    assert nm == model["bets"], (nm, model["bets"])
    tpos = {int(d): i for i, d in enumerate(tdays)}
    ND = len(tdays)

    # ---- grid sample
    rng = np.random.default_rng(0)
    variants = []                     # (fam, cfg, grid index)
    for fam in FAMS:
        full = lab3.grid_list(lab3.FAMILIES[fam]["grid"])
        pick = np.sort(rng.choice(len(full), min(NPER, len(full)), replace=False))
        variants += [(fam, full[g], int(g)) for g in pick]
    for rid, (fam, coin, cfg) in LIVE_RULES.items():
        full = lab3.grid_list(lab3.FAMILIES[fam]["grid"])
        g = full.index(cfg)
        if not any(v[0] == fam and v[2] == g for v in variants):
            variants.append((fam, cfg, g))
    log(f"{len(variants)} variants per coin x {len(pan)} coins")

    # markets where the two live rules bet (add-on accounting), for the "beyond the current live set" mode
    rule_mkts = {c: set() for c in pan}
    names, coins_of = [], []
    BV, BM, BJ, BP, BD, BL = [], [], [], [], [], []
    vid = 0
    for coin, d in pan.items():
        ctx = lab3.Ctx(coin, _Pan(d))
        day = d["open_ts"] // 86400
        dayidx = np.array([tpos.get(int(x), -1) for x in day])
        excl = np.zeros(len(day), bool)
        if model_mkts.get(coin):
            excl[list(model_mkts[coin])] = True
        inrule = np.zeros(len(day), bool)
        for rid, (fam, rc, cfg) in LIVE_RULES.items():
            if rc == coin:
                inrule[rule_bets(ctx, fam, cfg, excl, dayidx)[0]] = True
        rule_mkts[coin] = set(np.nonzero(inrule)[0].tolist())
        for fam, cfg, g in variants:
            m, j, pnl, di = rule_bets(ctx, fam, cfg, excl, dayidx)
            names.append(f"{fam}:{coin}:g{g}")
            coins_of.append(coin)
            BV.append(np.full(len(m), vid, np.int32))
            BM.append(m.astype(np.int32))
            BJ.append(j.astype(np.int8))
            BP.append(pnl.astype(np.float32))
            BD.append(di.astype(np.int16))
            BL.append(inrule[m])
            vid += 1
        ctx.cache.clear()
        log(f"  {coin} done ({vid} variants)")
    coins_of = np.array(coins_of)
    coin_code = {c: i for i, c in enumerate(pan)}
    BV, BM, BJ, BP, BD, BL = (np.concatenate(x) for x in (BV, BM, BJ, BP, BD, BL))
    BC = np.array([coin_code[c] for c in coins_of], np.int8)[BV]
    order = np.argsort(BD, kind="stable")
    BV, BM, BJ, BP, BD, BC, BL = (x[order] for x in (BV, BM, BJ, BP, BD, BC, BL))
    S = len(names)
    res["variants_tried"] = S
    res["luck_benchmark_sqrt_2lnS"] = round(math.sqrt(2 * math.log(S)), 2)
    oos = tdays[WARM:]
    res["oos_days"] = [time.strftime("%Y-%m-%d", time.gmtime(int(oos[0]) * 86400)),
                       time.strftime("%Y-%m-%d", time.gmtime(int(oos[-1]) * 86400)), int(len(oos))]
    log(f"{S} (coin, variant) pairs, {len(BV):,} add-on bets; luck benchmark {res['luck_benchmark_sqrt_2lnS']}")

    def analyse(keep):
        """Walk-forward selection on the bets in `keep` -> dict."""
        bv, bm, bj, bp, bd, bc, bl = (x[keep] for x in (BV, BM, BJ, BP, BD, BC, BL))
        M = np.bincount(bv.astype(np.int64) * ND + bd, weights=bp, minlength=S * ND).reshape(S, ND)
        NB = np.bincount(bv.astype(np.int64) * ND + bd, minlength=S * ND).reshape(S, ND)
        LB = np.bincount(bv, weights=bl, minlength=S)
        dstart = np.searchsorted(bd, np.arange(ND + 1))
        cs, cs2, cn = np.cumsum(M, 1), np.cumsum(M ** 2, 1), np.cumsum(NB, 1)
        out = {}

        def prior(i):                       # day-level t over test days 0..i-1 (days without bets = 0)
            s, s2, n = cs[:, i - 1], cs2[:, i - 1], cn[:, i - 1]
            mu = s / i
            var = (s2 - i * mu ** 2) / (i - 1)
            t = np.where(var > 1e-12, mu / np.sqrt(np.maximum(var, 1e-12)) * math.sqrt(i), 0.0)
            return np.where(n >= MIN_PRIOR, t, -np.inf)

        def pooled(i, chosen, rank):
            """One bet per market among the chosen variants on test day i -> (pnl, bets)."""
            a, b = dstart[i], dstart[i + 1]
            v = bv[a:b]
            k = np.isin(v, chosen)
            if not k.any():
                return 0.0, 0
            v, mm, jj, pp, cc = v[k], bm[a:b][k], bj[a:b][k], bp[a:b][k], bc[a:b][k]
            o = np.lexsort((rank[v], jj, mm, cc))
            mk = cc[o].astype(np.int64) * 10 ** 7 + mm[o]
            _, first = np.unique(mk, return_index=True)
            return float(pp[o][first].sum()), int(len(first))

        procs = {f"top{k}": k for k in KS}
        procs["t>=2.5"] = None
        daily = {k: np.zeros(ND - WARM) for k in procs}
        nbets = {k: np.zeros(ND - WARM) for k in procs}
        sel = {k: np.zeros((S, ND - WARM), bool) for k in procs}
        nsel_fixed = []
        for i in range(WARM, ND):
            t = prior(i)
            o = np.argsort(-t)
            rank = np.empty(S)
            rank[o] = np.arange(S)
            for k, K in procs.items():
                ch = o[:K] if K else np.nonzero(t >= T_FIXED)[0]
                ch = ch[np.isfinite(t[ch])]
                if K is None:
                    nsel_fixed.append(len(ch))
                sel[k][ch, i - WARM] = True
                daily[k][i - WARM], nbets[k][i - WARM] = pooled(i, ch, rank)
        out["walk_forward"] = {}
        for k in procs:
            st = stats(daily[k], nbets[k])
            cd = sel[k].sum(1)
            st["most_chosen"] = [(names[v], int(cd[v])) for v in np.argsort(-cd)[:8] if cd[v] > 0]
            st["distinct_variants_chosen"] = int((cd > 0).sum())
            if k == "t>=2.5":
                st["variants_chosen_per_day_min_mean_max"] = [int(min(nsel_fixed)), round(float(np.mean(nsel_fixed)), 1),
                                                              int(max(nsel_fixed))]
            out["walk_forward"][k] = st
            log(f"  WF {k:7s} {st['bets_per_day']:5.1f}/day {st['cents_per_bet']:+6.2f}c ${st['usd_per_day']:+.3f}/day "
                f"t {st['t']:5.2f} halves {st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} "
                f"last10 ${st['last10_usd']:+.2f} maxDD ${st['max_drawdown']:.2f} ({st['distinct_variants_chosen']} variants used)")
        out["daily_oos"] = {k: [round(float(x), 3) for x in v] for k, v in daily.items()}

        # the two live rules under the same accounting
        out["live_rules"] = {}
        for rid, (fam, coin, cfg) in LIVE_RULES.items():
            full = lab3.grid_list(lab3.FAMILIES[fam]["grid"])
            v = names.index(f"{fam}:{coin}:g{full.index(cfg)}")
            out["live_rules"][rid] = {"variant": names[v], "all_test_days": stats(M[v], NB[v]),
                                      "oos_days": stats(M[v, WARM:], NB[v, WARM:]),
                                      "days_chosen_top5": int(sel["top5"][v].sum()),
                                      "days_chosen_t>=2.5": int(sel["t>=2.5"][v].sum())}

        # single (coin, variant): scored only on the days the walk-forward chose it (top5 or t>=2.5)
        selany = sel["top5"] | sel["t>=2.5"]
        nd = ND - WARM
        cand = []
        for v in np.nonzero(selany.sum(1) > 0)[0]:
            st = stats(np.where(selany[v], M[v, WARM:], 0.0), np.where(selany[v], NB[v, WARM:], 0))
            st["id"] = names[v]
            st["days_chosen"] = int(selany[v].sum())
            st["days_chosen_top5"] = int(sel["top5"][v].sum())
            st["share_of_bets_in_live_rule_markets_all_days"] = round(float(LB[v] / max(NB[v].sum(), 1)), 2)
            st["passes"] = bool(st["days_chosen"] > nd / 2 and st["t"] >= 2.5 and st["first_half_usd_day"] > 0
                                and st["second_half_usd_day"] > 0 and st["last10_usd"] >= 0 and st["bets"] >= 100)
            cand.append(st)
        cand.sort(key=lambda s: (-s["days_chosen"], -s["t"]))
        out["n_ever_chosen"] = len(cand)
        out["n_chosen_on_most_days"] = int(sum(c["days_chosen"] > nd / 2 for c in cand))
        out["candidates_chosen_most"] = cand[:20]
        out["passing"] = [c for c in cand if c["passes"]]
        log(f"  {len(cand)} variants ever chosen; {out['n_chosen_on_most_days']} on > half the days; "
            f"{len(out['passing'])} pass all tests")
        for c in out["passing"][:15]:
            log(f"    PASS {c['id']:28s} chosen {c['days_chosen']:2d}/{nd} bets {c['bets']:4d} {c['cents_per_bet']:+6.2f}c "
                f"t {c['t']:5.2f} halves {c['first_half_usd_day']:+.3f}/{c['second_half_usd_day']:+.3f} "
                f"last10 {c['last10_usd']:+.2f} in-live-rule-mkts {c['share_of_bets_in_live_rule_markets_all_days']}")
        tt = np.array([tstat(M[v]) if NB[v].sum() >= 100 else -9 for v in range(S)])
        out["in_sample_best_t_not_a_result"] = [(names[v], round(float(tt[v]), 2), int(NB[v].sum()))
                                                for v in np.argsort(-tt)[:10]]
        # per coin: best walk-forward-chosen single variant on that coin (for the coin table)
        out["per_coin_most_chosen"] = {}
        for c in pan:
            cc = [x for x in cand if x["id"].split(":")[1] == c]
            if cc:
                out["per_coin_most_chosen"][c] = {k: cc[0][k] for k in ("id", "days_chosen", "bets", "cents_per_bet", "t",
                                                                         "first_half_usd_day", "second_half_usd_day",
                                                                         "last10_usd", "passes")}
        return out

    log("mode A: add-on next to the edge model (bets in markets the model does not bet)")
    res["A_next_to_edge_model"] = analyse(np.ones(len(BV), bool))
    log("mode B: add-on next to the edge model AND the two live rules (also drop markets those rules bet)")
    res["B_next_to_model_and_live_rules"] = analyse(~BL)
    res["runtime_s"] = round(time.time() - T0)
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    log("written results.json")


if __name__ == "__main__":
    main()
