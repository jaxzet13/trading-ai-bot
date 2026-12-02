"""Long-shot / favourite / late-window search (Dec 2 2026) on the 9 Kalshi 15-minute crypto series.

Research only: nothing here is read by the live bot. No API calls (cached panels only).

    nice -n 19 python3 research/longshot_dec2/search.py   -> research/longshot_dec2/results.json (+ log on stdout)

Accounting (per 1 contract): taker at the side's ask (YES = yes_ask, NO = 1 - yes_bid) in the FIRST minute of the
window where the rule's conditions hold, fee = edge.fee (unrounded 0.07 p (1-p)), one bet per market, settle 1/0.
Unlike the Dec 1 overnight search, prices from 1c to 99c are allowed (that search stopped at 5-95c / mid 4-96c).

Candidates = (coin or ALL-coins pooled, condition, side, side-ask band, minute window), all cut points fixed in advance.
Conditions are SIDE-SIGNED: "mom3>=1" on a NO bet means the spot moved down (toward NO) by >= 1 sigma in 3 min.

Days: complete UTC days (Oct 3 .. Dec 1). The first EARLY days are never used for selection (blind early-data check
of passers); walk-forward selection starts after them, with WARM warm-up days; OOS = the rest.

Selection / pass test = research/overnight_search/search.py pass_test (top-10 or prior t >= 3 on each OOS day,
chosen on > half the OOS days, t >= 2.5 on chosen days, both halves > 0, last 10 days >= 0, >= 100 bets) PLUS
(fixed in advance) still positive with +1c extra cost per bet. The same test is re-run on sign-flip and demeaned
bootstrap null worlds (same matrices, all cross-config correlation kept) to get the luck pass count.
"""
import json
import math
import os
import pickle
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kalshi15m import edge as E          # noqa: E402
from kalshi15m.strategies import ndtr    # noqa: E402

OUT = Path(__file__).resolve().parent
T0 = time.time()
CACHE = os.environ.get("PANEL_CACHE", str(ROOT / "data" / "research_cache" / "panels_dec2.pkl"))
EARLY, WARM, MIN_PRIOR, T_FIXED, KS = 10, 14, 30, 3.0, (1, 3, 5, 10)
NNULL = int(os.environ.get("NNULL", 20))
MIN = np.arange(1, 15)
np.seterr(all="ignore")

# ----------------------------------------------------------------------------- grid (fixed in advance)
BANDS = [(1, 3), (3, 6), (6, 10), (10, 15), (15, 20), (20, 30), (1, 10), (1, 20), (1, 30), (10, 30),
         (70, 80), (80, 90), (90, 95), (95, 98), (98, 100), (90, 98), (85, 95), (80, 98)]    # side ask cents lo<=c<hi
WINDOWS = [(m, m) for m in range(1, 15)] + [(1, 4), (5, 9), (10, 14), (1, 14), (8, 14), (11, 14), (12, 14)]
ZB = [(-np.inf, -1), (-1, 0), (0, 1), (1, np.inf), (-np.inf, 0), (0, np.inf)]
DM1 = [(-np.inf, -.03), (-.03, -.005), (-.005, .005), (.005, .03), (.03, np.inf), (-np.inf, -.005), (.005, np.inf)]
DM3 = [(-np.inf, -.05), (-.05, -.01), (-.01, .01), (.01, .05), (.05, np.inf), (-np.inf, -.01), (.01, np.inf)]
GAP = [(-np.inf, -.05), (-.05, -.02), (-.02, 0), (0, .02), (.02, np.inf), (-np.inf, 0), (0, np.inf)]
L3 = [(-np.inf, -1), (-1, 1), (1, np.inf)]


def build_conditions():
    C = [("always", ("a",))]
    for f in ("mom1", "mom3", "mom5"):
        C += [(f"{f}[{a},{b})", ("f", f, a, b)) for a, b in ZB]
    C += [(f"dmid1[{a},{b})", ("f", "dmid1", a, b)) for a, b in DM1]
    C += [(f"dmid3[{a},{b})", ("f", "dmid3", a, b)) for a, b in DM3]
    C += [(f"open_c[{a},{b})", ("f", "open_c", a, b)) for a, b in ((0, 20), (20, 40), (40, 60), (60, 80), (80, 101))]
    C += [("max_so_far>=50c", ("f", "maxsf", 0.5, np.inf)), ("max_so_far<50c", ("f", "maxsf", -np.inf, 0.5)),
          ("min_so_far<50c", ("f", "minsf", -np.inf, 0.5)), ("min_so_far>=50c", ("f", "minsf", 0.5, np.inf))]
    C += [(f"fvgap[{a},{b})", ("f", "fvgap", a, b)) for a, b in GAP]
    C += [(f"pmgap[{a},{b})", ("f", "pmgap", a, b)) for a, b in GAP]
    for f in ("lead1", "lead3"):
        C += [(f"{f}[{a},{b})", ("f", f, a, b)) for a, b in L3]
    C += [("leadlag3<-1", ("f", "leadlag3", -np.inf, -1)), ("leadlag3>=1", ("f", "leadlag3", 1, np.inf))]
    C += [(f"spread_c[{a},{b})", ("f", "spread_c", a, b)) for a, b in ((0, 1.5), (1.5, 2.5), (2.5, 4.5), (4.5, 1e9))]
    C += [(f"hour{h}-{h + 3}", ("h", tuple(range(h, h + 4)))) for h in range(0, 24, 4)]
    C += [("weekend=0", ("w", 0)), ("weekend=1", ("w", 1))]
    C += [(f"volreg[{a},{b})", ("f", "volreg", a, b)) for a, b in ((0, .8), (.8, 1.25), (1.25, np.inf))]
    C += [(f"prevz[{a},{b})", ("f", "prevz", a, b)) for a, b in L3 + [(-np.inf, 0), (0, np.inf)]]
    C += [("stale=0", ("f", "stale", -np.inf, .5)), ("stale>=2", ("f", "stale", 1.5, np.inf))]
    C += [("bounce(mom1>=0.5&mom5<-0.5)", ("bounce",)), ("fade(mom1<-0.5&mom5>=0.5)", ("fade",))]
    return C


CONDS = build_conditions()
NB, NW, NC = len(BANDS), len(WINDOWS), len(CONDS)
PER_COIN = NC * 2 * NB * NW


def decode(cid, units):
    u, r = divmod(int(cid), PER_COIN)
    c, r = divmod(r, 2 * NB * NW)
    s, r = divmod(r, NB * NW)
    b, w = divmod(r, NW)
    return {"coin": units[u], "cond": CONDS[c][0], "side": "YES" if s == 0 else "NO", "band_c": BANDS[b],
            "minutes": WINDOWS[w], "ci": c, "si": s}


def fmt_cfg(d):
    return (f"{d['coin'].replace('KX', '').replace('15M', '')} {d['side']} min {d['minutes'][0]}-{d['minutes'][1]} "
            f"ask {d['band_c'][0]}-{d['band_c'][1] - 1}c if {d['cond']}")


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


# ----------------------------------------------------------------------------- data
def fee_rounded(p):
    """Kalshi's real fee on a 1-contract order: 0.07 p (1-p) rounded UP to the next cent."""
    return np.ceil(np.round(E.TAKER * p * (1 - p) * 100, 6)) / 100


def make_cd(c, d, dayidx, base):
    P = d["P"]
    g = lambda k: np.asarray(P[k], float)
    ya, yb = g("yes_ask"), g("yes_bid")
    mid = (ya + yb) / 2
    v, spot, strike = g("vol1m"), g("spot"), g("strike")
    x = np.log(spot / strike)
    tau = (15 - MIN)[None, :].astype(float)
    q = ndtr(x / (v * np.sqrt(tau)))
    pm = g("p_model")
    dm1 = np.full_like(mid, np.nan)
    dm1[:, 1:] = mid[:, 1:] - mid[:, :-1]
    dm3 = np.full_like(mid, np.nan)
    dm3[:, 3:] = mid[:, 3:] - mid[:, :-3]
    st = np.zeros_like(mid)
    run = np.ones_like(mid, bool)
    for k in (1, 2, 3):
        eq = np.zeros_like(run)
        eq[:, k:] = mid[:, k:] == mid[:, :-k]
        run &= eq
        st += run
    L = "KXETH15M" if c == "KXBTC15M" else "KXBTC15M"
    ref_idx = {int(o): i for i, o in enumerate(base[L]["ots"])}
    idx = np.array([ref_idx.get(int(o), -1) for o in d["open_ts"]])
    lead1 = np.full((len(idx), 14), np.nan)
    lead3 = np.full((len(idx), 14), np.nan)
    ok = idx >= 0
    lead1[ok], lead3[ok] = base[L]["own1"][idx[ok]], base[L]["own3"][idx[ok]]
    own1, own3, own5 = g("r1") / v, g("r3") / (v * math.sqrt(3)), g("r5") / (v * math.sqrt(5))
    # signed (YES orientation) features; NO side uses the negative
    S = {"mom1": own1, "mom3": own3, "mom5": own5, "dmid1": dm1, "dmid3": dm3, "lead1": lead1, "lead3": lead3,
         "leadlag3": lead3 - own3, "prevz": g("prev_ret") / (v * math.sqrt(15))}
    res = (np.asarray(d["result"]) == 1).astype(float)[:, None]
    na = 1 - yb
    price = {0: ya, 1: na}
    side_mid = {0: mid, 1: 1 - mid}
    U = {}       # side-specific unsigned features
    for s in (0, 1):
        sm = side_mid[s]
        open_c = np.repeat(np.round(price[s][:, :1] * 100), 14, axis=1)
        U[s] = {"open_c": open_c, "maxsf": np.fmax.accumulate(np.nan_to_num(sm, nan=-1), axis=1),
                "minsf": np.fmin.accumulate(np.nan_to_num(sm, nan=2), axis=1),
                "fvgap": (q if s == 0 else 1 - q) - price[s] - E.fee(price[s]),
                "pmgap": (pm if s == 0 else 1 - pm) - price[s] - E.fee(price[s])}
    common = {"spread_c": np.round((ya - yb) * 100), "volreg": v / g("vol240"), "stale": st}
    cents = {s: np.round(price[s] * 100) for s in (0, 1)}
    valid = np.isfinite(ya) & np.isfinite(yb) & (ya > 0.005) & (ya < 0.995) & (yb > 0.005) & (yb < 0.995) & (ya >= yb)
    pnl = {0: res - ya - E.fee(ya), 1: (1 - res) - na - E.fee(na)}
    pnl_r = {0: res - ya - fee_rounded(ya), 1: (1 - res) - na - fee_rounded(na)}
    return {"S": S, "U": U, "C": common, "valid": valid, "cents": cents, "pnl": pnl, "pnl_r": pnl_r,
            "hour": g("hour"), "wkd": g("dow") >= 5, "di": dayidx, "M": len(dayidx)}


def cmask(cd, spec, s):
    k = spec[0]
    sg = 1.0 if s == 0 else -1.0
    if k == "a":
        return np.ones((cd["M"], 14), bool)
    if k == "f":
        f = spec[1]
        if f in cd["S"]:
            v = sg * cd["S"][f]
        elif f in cd["U"][s]:
            v = cd["U"][s][f]
        else:
            v = cd["C"][f]
        return (v >= spec[2]) & (v < spec[3])
    if k == "h":
        return np.isin(cd["hour"], spec[1])
    if k == "w":
        return cd["wkd"] == bool(spec[1])
    if k == "bounce":
        return (sg * cd["S"]["mom1"] >= 0.5) & (sg * cd["S"]["mom5"] < -0.5)
    if k == "fade":
        return (sg * cd["S"]["mom1"] < -0.5) & (sg * cd["S"]["mom5"] >= 0.5)
    raise ValueError(spec)


def side_band(cd, s, bands):
    c = cd["cents"][s]
    ok = cd["valid"] & np.isfinite(c) & (cd["di"] >= 0)[:, None]
    return np.stack([ok & (c >= lo) & (c < hi) for lo, hi in bands])


def first_hits(mask, windows):
    nxt = np.full(mask.shape[:-1] + (15,), 99, np.int16)
    for j in range(13, -1, -1):
        nxt[..., j] = np.where(mask[..., j], j, nxt[..., j + 1])
    A = np.array([a - 1 for a, _ in windows])
    Bd = np.array([b - 1 for _, b in windows])
    F = nxt[..., A]
    return F, F <= Bd


def score_coin(cd, ND):
    out_p = np.zeros((PER_COIN, ND), np.float32)
    out_n = np.zeros((PER_COIN, ND), np.int16)
    di = np.where(cd["di"] >= 0, cd["di"], 0)
    SB = {s: side_band(cd, s, BANDS) for s in (0, 1)}
    off = 0
    cfg = (np.arange(NB)[:, None, None] * NW + np.arange(NW)[None, None, :])
    for ci, (_, spec) in enumerate(CONDS):
        for s in (0, 1):
            mask = SB[s] & cmask(cd, spec, s)[None]
            F, H = first_hits(mask, WINDOWS)
            Fc = np.minimum(F, 13).astype(np.int64)
            val = np.where(H, np.take_along_axis(cd["pnl"][s][None], Fc, axis=2), 0.0)
            key = (np.broadcast_to(cfg, H.shape) * ND + di[None, :, None]).ravel()
            n = NB * NW
            out_p[off:off + n] = np.bincount(key, weights=val.ravel(), minlength=n * ND).reshape(n, ND)
            out_n[off:off + n] = np.bincount(key, weights=H.ravel(), minlength=n * ND).reshape(n, ND)
            off += n
    assert off == PER_COIN
    return out_p, out_n


def eval_cfg(cid, units, CD, pnl_key="pnl"):
    """-> (day idx, market, minute, pnl) of one config (for ALL: concatenated over coins)."""
    d = decode(cid, units)
    coins = [c for c in units if c != "ALL"] if d["coin"] == "ALL" else [d["coin"]]
    out = []
    for c in coins:
        cd = CD[c]
        s = d["si"]
        mask = side_band(cd, s, [d["band_c"]]) & cmask(cd, CONDS[d["ci"]][1], s)[None]
        F, H = first_hits(mask, [d["minutes"]])
        mk = np.nonzero(H[0, :, 0])[0]
        j = F[0, mk, 0].astype(np.int64)
        out.append((cd["di"][mk], mk, j + 1, cd[pnl_key][s][mk, j], np.full(len(mk), c)))
    return tuple(np.concatenate(z) for z in zip(*out))


# ----------------------------------------------------------------------------- statistics (same as fv_addons/test.py)
def tstat(dd):
    dd = np.asarray(dd, float)
    if len(dd) < 3:
        return 0.0
    s = dd.std(ddof=1)
    return float(dd.mean() / s * math.sqrt(len(dd))) if s > 0 else 0.0


def stats(dd, nb, extra=0.0):
    dd, nb = np.asarray(dd, float), np.asarray(nb, float)
    dd = dd - extra * nb
    cum = np.cumsum(dd)
    h = len(dd) // 2
    n = nb.sum()
    act = nb > 0
    return {"days": int(len(dd)), "bets": int(n), "bets_per_day": round(float(nb.mean()), 2),
            "cents_per_bet": round(100 * float(dd.sum() / n), 2) if n else 0.0,
            "usd_per_day": round(float(dd.mean()), 3), "pnl": round(float(dd.sum()), 2), "t": round(tstat(dd), 2),
            "days_up": int((dd > 0).sum()), "days_with_bets": int(act.sum()),
            "pct_days_up_of_days_with_bets": round(100 * float((dd[act] > 0).mean()), 1) if act.any() else 0.0,
            "first_half_usd_day": round(float(dd[:h].mean()), 3), "second_half_usd_day": round(float(dd[h:].mean()), 3),
            "last10_usd": round(float(dd[-10:].sum()), 2), "last10_bets": int(nb[-10:].sum()),
            "max_drawdown": round(float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()), 2) if len(dd) else 0.0,
            "best_day_share_of_pnl": round(float(dd.max() / dd.sum()), 2) if dd.sum() > 0 else None}


def prior_t(s1, s2, nn, i):
    mu = s1 / i
    var = (s2 - i * mu ** 2) / (i - 1)
    t = np.where(var > 1e-12, mu / np.sqrt(np.maximum(var, 1e-12)) * math.sqrt(i), 0.0)
    return np.where(nn >= MIN_PRIOR, t, -np.inf)


def pass_test(Mp, Mn, units, full=True):
    """Mp, Mn: (S, NS) over the selection domain (warm-up + OOS days). Same test as overnight_search.pass_test,
    plus: positive total with +1c extra cost per bet. Returns (candidates, n_pass)."""
    NS = Mp.shape[1]
    nd = NS - WARM
    S = Mp.shape[0]
    s1, s2, nn = np.zeros(S), np.zeros(S), np.zeros(S)
    sel_days = {}
    for i in range(NS):
        if i >= WARM:
            t = prior_t(s1, s2, nn, i)
            ch = set(np.nonzero(t >= T_FIXED)[0].tolist()) | set(np.argpartition(-t, 10)[:10].tolist())
            for c in ch:
                if np.isfinite(t[c]):
                    sel_days.setdefault(c, np.zeros(nd, bool))[i - WARM] = True
        x = Mp[:, i].astype(np.float64)
        s1 += x
        s2 += x * x
        nn += Mn[:, i]
    cand, npass = [], 0
    for c, m in sel_days.items():
        if m.sum() <= nd / 2 and not full:
            continue
        dd = np.where(m, Mp[c, WARM:], 0.0)
        nb = np.where(m, Mn[c, WARM:], 0)
        st = stats(dd, nb)
        st1 = stats(dd, nb, extra=0.01)
        ok = bool(m.sum() > nd / 2 and st["t"] >= 2.5 and st["first_half_usd_day"] > 0 and st["second_half_usd_day"] > 0
                  and st["last10_usd"] >= 0 and st["bets"] >= 100 and st1["pnl"] > 0)
        npass += ok
        if full:
            st["id"] = int(c)
            st["rule"] = {k: v for k, v in decode(c, units).items() if k not in ("ci", "si")}
            st["rule_text"] = fmt_cfg(decode(c, units))
            st["days_chosen"] = int(m.sum())
            st["passes"] = ok
            st["with_1c_extra_cost"] = {k: st1[k] for k in ("cents_per_bet", "pnl", "t", "first_half_usd_day",
                                                            "second_half_usd_day", "last10_usd")}
            cand.append(st)
    cand.sort(key=lambda s: (-s["days_chosen"], -s["t"]))
    return cand, npass


# ----------------------------------------------------------------------------- main
def main():
    pan = pickle.load(open(CACHE, "rb"))
    log("panels loaded")
    coins = list(pan)
    allday = np.concatenate([pan[c]["open_ts"] // 86400 for c in coins])
    ud, cnt = np.unique(allday, return_counts=True)
    days = ud[cnt >= 0.9 * np.median(cnt)]
    fmt = lambda d: time.strftime("%Y-%m-%d", time.gmtime(int(d) * 86400))
    ND = len(days)
    dpos = {int(d): i for i, d in enumerate(days)}
    log(f"{ND} complete days {fmt(days[0])}..{fmt(days[-1])}; early {EARLY}, warm {WARM}, OOS {ND - EARLY - WARM} "
        f"({fmt(days[EARLY + WARM])}..{fmt(days[-1])})")
    base = {}
    for c in ("KXBTC15M", "KXETH15M"):
        P = pan[c]["P"]
        v = np.asarray(P["vol1m"], float)
        base[c] = {"ots": pan[c]["open_ts"], "own1": np.asarray(P["r1"], float) / v,
                   "own3": np.asarray(P["r3"], float) / (v * math.sqrt(3))}
    CD = {}
    for c in coins:
        di = np.array([dpos.get(int(x), -1) for x in pan[c]["open_ts"] // 86400])
        CD[c] = make_cd(c, pan[c], di, base)
    del pan
    units = coins + ["ALL"]
    S = PER_COIN * len(units)
    log(f"{NC} conditions x 2 sides x {NB} bands x {NW} windows = {PER_COIN:,}/unit x {len(units)} units = {S:,} configs")
    Mp = np.zeros((S, ND), np.float32)
    Mn = np.zeros((S, ND), np.int16)
    for i, c in enumerate(coins):
        p_, n_ = score_coin(CD[c], ND)
        Mp[i * PER_COIN:(i + 1) * PER_COIN], Mn[i * PER_COIN:(i + 1) * PER_COIN] = p_, n_
        Mp[9 * PER_COIN:] += p_
        Mn[9 * PER_COIN:] += n_
        log(f"  scored {c}")
    rng = np.random.default_rng(1)
    for cid in rng.choice(np.nonzero(Mn.sum(1) > 0)[0], 30, replace=False):
        di, mk, j, pn, _ = eval_cfg(cid, units, CD)
        k = di >= 0
        assert k.sum() == Mn[cid].sum() and abs(pn[k].sum() - Mp[cid].sum()) < 1e-2, cid
    log("sanity check passed")
    res = {"settings": {"early_days": EARLY, "warm_days": WARM, "min_prior_bets": MIN_PRIOR, "t_fixed": T_FIXED,
                        "bands_cents_lo_le_c_lt_hi": BANDS, "windows": WINDOWS, "conditions": [c[0] for c in CONDS],
                        "n_conditions": NC, "units": units, "nnull": NNULL},
           "days": [fmt(days[0]), fmt(days[-1]), ND], "early_days": [fmt(days[0]), fmt(days[EARLY - 1]), EARLY],
           "oos_days": [fmt(days[EARLY + WARM]), fmt(days[-1]), ND - EARLY - WARM],
           "configs_evaluated": S, "configs_with_any_bet": int((Mn.sum(1) > 0).sum()),
           "luck_benchmark_sqrt_2lnS": round(math.sqrt(2 * math.log(S)), 2)}

    # ---- descriptive (NOT a selection result): bare cells pooled over all coins, all days
    desc = []
    for b, band in enumerate(BANDS):
        for s in (0, 1):
            for w in (14, 15, 16):      # (1,4) (5,9) (10,14)
                cid = 9 * PER_COIN + ((0 * 2 + s) * NB + b) * NW + w
                st = stats(Mp[cid], Mn[cid])
                desc.append({"cell": fmt_cfg(decode(cid, units)), **{k: st[k] for k in ("bets", "cents_per_bet", "t",
                                                                                     "first_half_usd_day",
                                                                                     "second_half_usd_day")}})
    res["bare_cells_all_coins_all_days_descriptive"] = desc

    # ---- selection domain: days EARLY.. ; walk-forward procedures
    Sp, Sn = Mp[:, EARLY:], Mn[:, EARLY:]
    NS = ND - EARLY
    nd = NS - WARM
    s1, s2, nn = np.zeros(S), np.zeros(S), np.zeros(S)
    cache = {}
    procs = {f"top{k}": k for k in KS}
    procs["t>=3"] = None
    daily = {k: np.zeros(nd) for k in procs}
    nbets = {k: np.zeros(nd) for k in procs}
    used = {k: {} for k in procs}
    for i in range(NS):
        if i >= WARM:
            t = prior_t(s1, s2, nn, i)
            for k, K in procs.items():
                if K is None:
                    ch = np.nonzero(t >= T_FIXED)[0]
                else:
                    ch = np.argpartition(-t, K)[:K]
                ch = ch[np.isfinite(t[ch])]
                ch = ch[np.argsort(-t[ch])]
                rows = []
                for r, cid in enumerate(ch[:400]):          # cap the t>=3 pool at its 400 best (cost)
                    used[k][int(cid)] = used[k].get(int(cid), 0) + 1
                    if int(cid) not in cache:
                        cache[int(cid)] = eval_cfg(int(cid), units, CD)
                    di, mk, j, pn, cc = cache[int(cid)]
                    q = di == i + EARLY
                    if q.any():
                        rows.append((cc[q], mk[q], j[q], np.full(q.sum(), r), pn[q]))
                if rows:
                    cc, mk, jj, rk, pn = (np.concatenate(z) for z in zip(*rows))
                    o = np.lexsort((rk, jj, mk, cc))
                    key = np.array([f"{a}|{b}" for a, b in zip(cc[o], mk[o])])
                    _, first = np.unique(key, return_index=True)
                    daily[k][i - WARM], nbets[k][i - WARM] = float(pn[o][first].sum()), len(first)
        x = Sp[:, i].astype(np.float64)
        s1 += x
        s2 += x * x
        nn += Sn[:, i]
    res["walk_forward"] = {}
    for k in procs:
        st = stats(daily[k], nbets[k])
        st["with_1c_extra_cost"] = {kk: v for kk, v in stats(daily[k], nbets[k], 0.01).items()
                                    if kk in ("cents_per_bet", "pnl", "t")}
        st["most_chosen"] = [(fmt_cfg(decode(c, units)), n) for c, n in sorted(used[k].items(), key=lambda z: -z[1])[:8]]
        st["distinct_configs_chosen"] = len(used[k])
        res["walk_forward"][k] = st
        log(f"  WF {k:6s} {st['bets_per_day']:6.1f}/day {st['cents_per_bet']:+6.2f}c ${st['usd_per_day']:+.3f}/day "
            f"t {st['t']:5.2f} halves {st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} "
            f"last10 {st['last10_usd']:+.2f} maxDD {st['max_drawdown']:.2f} up {st['pct_days_up_of_days_with_bets']}%")
    res["daily_oos_walk_forward"] = {k: [round(float(x), 3) for x in v] for k, v in daily.items()}

    # ---- single-config pass test
    cand, npass = pass_test(Sp, Sn, units, full=True)
    passing = [c for c in cand if c["passes"]]
    most = [c for c in cand if c["days_chosen"] > nd / 2]
    seen = {}
    for c in passing:
        key = tuple(np.round(Sp[c["id"], WARM:], 4))
        if key in seen:
            c["same_bets_as"] = seen[key]
        else:
            seen[key] = c["id"]
    res["n_ever_chosen"] = len(cand)
    res["n_chosen_on_most_days"] = len(most)
    res["n_passing_configs"] = len(passing)
    res["n_passing_distinct_bet_streams"] = len(seen)
    log(f"{len(cand)} configs ever chosen; {len(most)} on > half the OOS days; {len(passing)} pass ({len(seen)} distinct)")
    for c in passing:          # blind early-data check (days 0..EARLY-1, never used to choose) + rounded-fee version
        st = stats(Mp[c["id"], :EARLY], Mn[c["id"], :EARLY])
        c["early_period"] = {k: st[k] for k in ("days", "bets", "cents_per_bet", "usd_per_day", "t", "days_up")}
        di, mk, j, pnr, cc = eval_cfg(c["id"], units, CD, "pnl_r")
        oos = di >= EARLY + WARM
        c["full_oos_unconditional_rounded_fee_cents_per_bet"] = round(100 * float(pnr[oos].mean()), 2) if oos.any() else None
        st = stats(Sp[c["id"], WARM:], Sn[c["id"], WARM:])
        c["full_oos_unconditional"] = {k: st[k] for k in ("bets", "cents_per_bet", "t", "first_half_usd_day",
                                                          "second_half_usd_day", "pct_days_up_of_days_with_bets")}
    res["passing"] = passing
    res["top_candidates_chosen_most"] = [c for c in cand[:30]]
    for c in passing + [x for x in cand[:15] if not x["passes"]]:
        e = c.get("early_period", {})
        log(f"  {'PASS' if c['passes'] else 'fail'} {c['rule_text']:60s} ch {c['days_chosen']}/{nd} b {c['bets']} "
            f"{c['cents_per_bet']:+.2f}c t {c['t']:.2f} h {c['first_half_usd_day']:+.3f}/{c['second_half_usd_day']:+.3f} "
            f"l10 {c['last10_usd']:+.2f} up {c['pct_days_up_of_days_with_bets']}% dd {c['max_drawdown']} "
            f"+1c {c['with_1c_extra_cost']['cents_per_bet']:+.2f}c | early {e.get('bets')}b {e.get('cents_per_bet')}c "
            f"t {e.get('t')}")

    # ---- null calibration of the pass test
    rng = np.random.default_rng(7)
    nulls = {"sign_flip": [], "demeaned_bootstrap": []}
    tot_p = Sp.sum(1, dtype=np.float64)
    tot_n = np.maximum(Sn.sum(1, dtype=np.float64), 1)
    mean_pb = (tot_p / tot_n).astype(np.float32)[:, None]
    for r in range(NNULL):
        sg = rng.choice([-1.0, 1.0], NS).astype(np.float32)
        _, n1 = pass_test(Sp * sg[None, :], Sn, units, full=False)
        nulls["sign_flip"].append(n1)
        perm = rng.integers(0, NS, NS)
        M0 = (Sp - Sn * mean_pb)[:, perm]
        _, n2 = pass_test(M0, Sn[:, perm], units, full=False)
        del M0
        nulls["demeaned_bootstrap"].append(n2)
        log(f"  null {r + 1}/{NNULL}: sign-flip {n1}, demeaned bootstrap {n2}")
        res["null_calibration_pass_counts"] = nulls
        (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    tot = Mn.sum(1)
    mu, sd = Mp.astype(float).mean(1), Mp.astype(float).std(1, ddof=1)
    tt = np.where((tot >= 100) & (sd > 0), mu / np.maximum(sd, 1e-12) * math.sqrt(ND), -9)
    res["in_sample_best_t_all_days_not_a_result"] = [(fmt_cfg(decode(c, units)), round(float(tt[c]), 2), int(tot[c]))
                                                     for c in np.argsort(-tt)[:15]]
    res["runtime_s"] = round(time.time() - T0)
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    log("written results.json")


if __name__ == "__main__":
    main()
