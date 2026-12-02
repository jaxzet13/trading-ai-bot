"""Cross-market / basket search on the 9 Kalshi 15-minute crypto series (Dec 2 2026). Research only, local data only.

    nice -n 19 python3 research/combos_dec2/build.py     # -> aligned.npz
    nice -n 19 python3 research/combos_dec2/search.py    # -> results.json (+ log on stdout)

Accounting (1 contract per leg): taker at the side's ask (YES = yes_ask, NO = 1 - yes_bid) + kalshi15m.edge.fee, at the
FIRST minute of the window where the condition holds and the side ask is in the band (and 5c..95c); one bet per market per
config; settles 1/0. A "basket" config (group ALL or ALTS) bets every coin of the group whose own condition holds, so a
basket is up to 9 (7) leg bets in the same 15-minute window; days are the unit for every t.

Every signal is cross-market (uses the OTHER coins' Kalshi quotes or spot moves at the same minute, or their previous
window). Notation: mid = (yes_ask+yes_bid)/2, lz = logit(clip(mid,.02,.98)), zret = ret_from_open/(vol1m*sqrt(minute)),
z1 = r1/vol1m, z3 = r3/(vol1m*sqrt3), dm1/dm3 = 1/3-minute change of mid, om(x) = mean of x over the other 8 coins.
"""
import json, math, os, sys, time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kalshi15m.edge import fee                       # noqa: E402

OUT = Path(__file__).resolve().parent
T0 = time.time()
np.seterr(all="ignore")
WARM, MIN_PRIOR, T_FIXED = 14, 30, 3.0
NNULL = int(os.environ.get("NNULL", 20))


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


Z = np.load(OUT / "aligned.npz")
COINS = [str(c) for c in Z["coins"]]
ots, res = Z["ots"], Z["result"].astype(np.float32)
ya, yb = Z["yes_ask"].astype(np.float64), Z["yes_bid"].astype(np.float64)
Wn = len(ots)
MINUTE = np.arange(1, 15)[None, None, :].astype(float)

# ---------------------------------------------------------------- days (complete UTC days only)
day = ots // 86400
ud, cnt = np.unique(day, return_counts=True)
keep_days = ud[cnt >= 0.9 * 96]
DAYS = keep_days
ND = len(DAYS)
dpos = {int(d): i for i, d in enumerate(DAYS)}
di = np.array([dpos.get(int(d), -1) for d in day])
fmt = lambda d: time.strftime("%Y-%m-%d", time.gmtime(int(d) * 86400))
D1 = np.zeros((Wn, ND), np.float64)
D1[di >= 0, di[di >= 0]] = 1.0

# ---------------------------------------------------------------- prices / pnl per leg
pY = ya + fee(ya)
nA = 1 - yb
pN = nA + fee(nA)
R3 = res[:, :, None]
PNL_Y = R3 - pY
PNL_N = (1 - R3) - pN
okY = np.isfinite(ya) & (ya >= 0.05) & (ya <= 0.95)
okN = np.isfinite(yb) & (nA >= 0.05) & (nA <= 0.95)
BANDS = [(5, 30), (30, 50), (50, 70), (70, 96), (20, 80), (5, 96)]
WINS = [(1, 3), (4, 7), (8, 11), (12, 14), (1, 14), (4, 13)]
inY = [okY & (ya * 100 >= lo - 1e-9) & (ya * 100 < hi - 1e-9) for lo, hi in BANDS]
inN = [okN & (nA * 100 >= lo - 1e-9) & (nA * 100 < hi - 1e-9) for lo, hi in BANDS]

# ---------------------------------------------------------------- signals
def om(X):
    f = np.isfinite(X)
    s = np.nansum(X, 1, keepdims=True)
    n = f.sum(1, keepdims=True)
    return np.where(f, (s - np.nan_to_num(X)) / np.maximum(n - 1, 1), s / np.maximum(n, 1))


mid = (ya + yb) / 2
lz = np.log(np.clip(mid, .02, .98) / (1 - np.clip(mid, .02, .98)))
v = Z["vol1m"].astype(np.float64)
zret = Z["ret_from_open"] / (v * np.sqrt(MINUTE))
z1 = Z["r1"] / v
z3 = Z["r3"] / (v * math.sqrt(3))
dm1 = np.full_like(mid, np.nan); dm1[:, :, 1:] = mid[:, :, 1:] - mid[:, :, :-1]
dm3 = np.full_like(mid, np.nan); dm3[:, :, 3:] = mid[:, :, 3:] - mid[:, :, :-3]
up = (mid > 0.5).astype(float); dn = (mid < 0.5).astype(float)
agree = (up.sum(1, keepdims=True) - up) - (dn.sum(1, keepdims=True) - dn)
# previous window (open_ts - 900) of the other coins
prev = {int(o): i for i, o in enumerate(ots)}
pidx = np.array([prev.get(int(o) - 900, -1) for o in ots])
pres = np.where(pidx[:, None] >= 0, res[pidx], np.nan)                       # (W, 9)
pu = np.nan_to_num(pres); pd_ = np.nan_to_num(1 - pres)
prevres = ((pu.sum(1, keepdims=True) - pu) - (pd_.sum(1, keepdims=True) - pd_))
prevres = np.where(pidx[:, None] >= 0, prevres, np.nan)[:, :, None] * np.ones((1, 1, 14))
prevz = Z["prev_ret"] / (v * math.sqrt(15))
lead = np.where(np.arange(9)[None, :, None] == 0, zret[:, 1:2], np.where(np.arange(9)[None, :, None] == 1, zret[:, 0:1],
                (zret[:, 0:1] + zret[:, 1:2]) / 2))
ZC = [0.5, 1.0, 1.5, 2.0]
SIGS = {
    "dz_mid": (lz - om(lz), ZC, "own implied logit minus the other coins' mean implied logit"),
    "dret": (zret - om(zret), ZC, "own normalized move since open minus the others' mean"),
    "bret": (om(zret), ZC, "others' mean normalized move since open"),
    "bz": (om(lz), ZC, "others' mean implied logit"),
    "lag1": (om(z1) - z1, ZC, "others' mean 1-min normalized return minus own"),
    "lag3": (om(z3) - z3, ZC, "others' mean 3-min normalized return minus own"),
    "bdm1": (om(dm1) - dm1, [0.02, 0.04, 0.07, 0.10], "others' mean 1-min mid change minus own"),
    "bdm3": (om(dm3) - dm3, [0.03, 0.06, 0.10, 0.15], "others' mean 3-min mid change minus own"),
    "agree": (agree, [2, 4, 6, 8], "#others with mid>0.5 minus #others with mid<0.5"),
    "prevres": (prevres, [2, 4, 6, 8], "previous window: #others settled YES minus #others settled NO"),
    "prevb": (om(prevz), ZC, "previous window: others' mean normalized return"),
    "leadgap": (lead - zret, ZC, "BTC/ETH mean normalized move since open (other one for BTC/ETH) minus own"),
}
KINDS = ["fol", "fad", "pY", "pN", "nY", "nN"]
GROUPS = COINS + ["ALL", "ALTS"]
NG = len(GROUPS)
SIGN = list(SIGS)
NCFG = len(SIGN) * 4 * len(KINDS) * len(BANDS) * len(WINS) * NG


def cid(s, c, k, b, w):
    return ((((s * 4 + c) * len(KINDS) + k) * len(BANDS) + b) * len(WINS) + w) * NG


def decode(i):
    i, g = divmod(int(i), NG)
    i, w = divmod(i, len(WINS))
    i, b = divmod(i, len(BANDS))
    i, k = divmod(i, len(KINDS))
    s, c = divmod(i, 4)
    nm = SIGN[s]
    return {"signal": nm, "cut": SIGS[nm][1][c], "kind": KINDS[k], "band_c": BANDS[b], "minutes": WINS[w],
            "group": GROUPS[g]}


def side_of(S, cut, kind):
    pos, neg = S >= cut, S <= -cut
    z = np.zeros(S.shape, np.int8)
    if kind == "fol":
        z[pos] = 1; z[neg] = -1
    elif kind == "fad":
        z[pos] = -1; z[neg] = 1
    elif kind == "pY":
        z[pos] = 1
    elif kind == "pN":
        z[pos] = -1
    elif kind == "nY":
        z[neg] = 1
    else:
        z[neg] = -1
    return z


def leg_bets(side, b, w):
    """-> per-market pnl (W, 9) (nan = no bet) and the entry minute index."""
    valid = ((side == 1) & inY[b]) | ((side == -1) & inN[b])
    a, zz = WINS[w]
    sub = valid[:, :, a - 1:zz]
    has = sub.any(2)
    j = sub.argmax(2) + a - 1
    jj = j[:, :, None]
    sd = np.take_along_axis(side, jj, 2)[:, :, 0]
    pn = np.where(sd == 1, np.take_along_axis(PNL_Y, jj, 2)[:, :, 0], np.take_along_axis(PNL_N, jj, 2)[:, :, 0])
    return np.where(has, pn, np.nan), j


def to_groups(pn):
    has = np.isfinite(pn)
    p = np.nan_to_num(pn)
    dp = p.T @ D1          # (9, ND)
    dn = has.astype(float).T @ D1
    gp = np.vstack([dp, dp.sum(0, keepdims=True), dp[2:].sum(0, keepdims=True)])
    gn = np.vstack([dn, dn.sum(0, keepdims=True), dn[2:].sum(0, keepdims=True)])
    return gp, gn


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
            "pct_days_positive_of_active": round(100 * float((dd[act] > 0).mean()), 1) if act.any() else 0.0,
            "first_half_usd_day": round(float(dd[:h].mean()), 3), "second_half_usd_day": round(float(dd[h:].mean()), 3),
            "last10_usd": round(float(dd[-10:].sum()), 2),
            "max_drawdown": round(float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()), 2) if len(dd) else 0.0}


def passes(st, st1):
    return bool(st["t"] >= 2.5 and st["first_half_usd_day"] > 0 and st["second_half_usd_day"] > 0
                and st["last10_usd"] >= 0 and st["bets"] >= 100 and st1["pnl"] > 0)


def pass_test(Mp, Mn, full=True):
    """Walk-forward single-config test (same as research/overnight_search): a config is 'chosen' on OOS day i if it is in
    the top 10 or has prior day-level t >= 3 over days 0..i-1 (>= 30 prior bets); scored on its chosen days only.
    PASS: chosen on > half the OOS days, t >= 2.5, both halves > 0, last 10 OOS days >= 0, >= 100 bets, and still
    positive with +1c extra cost per leg."""
    nd = ND - WARM
    S = Mp.shape[0]
    sel = {}
    s1, s2, nn = np.zeros(S), np.zeros(S), np.zeros(S)
    for i in range(ND):
        if i >= WARM:
            mu = s1 / i
            var = (s2 - i * mu ** 2) / (i - 1)
            t = np.where(var > 1e-12, mu / np.sqrt(np.maximum(var, 1e-12)) * math.sqrt(i), 0.0)
            t = np.where(nn >= MIN_PRIOR, t, -np.inf)
            ch = set(np.nonzero(t >= T_FIXED)[0].tolist()) | set(np.argpartition(-t, 10)[:10].tolist())
            for c in ch:
                if np.isfinite(t[c]):
                    sel.setdefault(c, np.zeros(nd, bool))[i - WARM] = True
        x = Mp[:, i].astype(np.float64)
        s1 += x; s2 += x * x; nn += Mn[:, i]
    out, npass = [], 0
    for c, m in sel.items():
        if m.sum() <= nd / 2:
            continue
        dd = np.where(m, Mp[c, WARM:], 0.0)
        nb = np.where(m, Mn[c, WARM:], 0)
        st, st1 = stats(dd, nb), stats(dd, nb, 0.01)
        ok = passes(st, st1)
        npass += ok
        if full:
            st.update(id=int(c), rule=decode(c), days_chosen=int(m.sum()), passes=ok,
                      with_1c_extra={k: st1[k] for k in ("cents_per_bet", "usd_per_day", "t", "pnl")})
            out.append(st)
    out.sort(key=lambda s: (-s["passes"], -s["t"]))
    return out, npass


def topk(Mp, Mn, K):
    """Walk-forward portfolio: each OOS day, hold the K configs with the best prior day-level t (1/K contract each)."""
    nd = ND - WARM
    dd, nb = np.zeros(nd), np.zeros(nd)
    for i in range(WARM, ND):
        x, n = Mp[:, :i].astype(np.float64), Mn[:, :i]
        mu, sd = x.mean(1), x.std(1, ddof=1)
        t = np.where((sd > 1e-12) & (n.sum(1) >= MIN_PRIOR), mu / sd * math.sqrt(i), -np.inf)
        ch = np.argpartition(-t, K)[:K]
        dd[i - WARM] = Mp[ch, i].mean()
        nb[i - WARM] = Mn[ch, i].sum() / K
    return dd, nb


def main():
    log(f"{Wn} aligned windows; {ND} complete days {fmt(DAYS[0])}..{fmt(DAYS[-1])}; OOS {fmt(DAYS[WARM])}..; {NCFG:,} configs")
    Mp = np.zeros((NCFG, ND), np.float32)
    Mn = np.zeros((NCFG, ND), np.float32)
    for s, nm in enumerate(SIGN):
        S, cuts, _ = SIGS[nm]
        for c, cut in enumerate(cuts):
            for k, kind in enumerate(KINDS):
                side = side_of(S, cut, kind)
                for b in range(len(BANDS)):
                    for w in range(len(WINS)):
                        pn, _ = leg_bets(side, b, w)
                        gp, gn = to_groups(pn)
                        i0 = cid(s, c, k, b, w)
                        Mp[i0:i0 + NG] = gp; Mn[i0:i0 + NG] = gn
        log(f"  signal {nm} done")
    np.savez_compressed(OUT / "matrix.npz", Mp=Mp, Mn=Mn)
    tot_n = Mn.sum(1)
    live = tot_n >= 100
    log(f"{int(live.sum()):,} configs with >= 100 bets over all days; luck benchmark sqrt(2lnS) = {math.sqrt(2*math.log(live.sum())):.2f}")
    fullt = np.array([tstat(Mp[i]) if live[i] else 0 for i in range(NCFG)])
    res_ = {"configs": NCFG, "configs_100plus_bets": int(live.sum()), "days": [fmt(DAYS[0]), fmt(DAYS[-1]), ND],
            "oos_days": [fmt(DAYS[WARM]), fmt(DAYS[-1]), ND - WARM],
            "luck_benchmark": round(math.sqrt(2 * math.log(live.sum())), 2),
            "max_full_period_t": round(float(fullt.max()), 2), "min_full_period_t": round(float(fullt.min()), 2),
            "signals": {k: v[2] for k, v in SIGS.items()}, "bands_c": BANDS, "windows": WINS, "groups": GROUPS}
    log(f"full-period (in-sample) t range {fullt.min():.2f} .. {fullt.max():.2f}")
    # a-priori hypotheses, fixed before looking (no selection): full-period stats
    AP = {"H1 alts catch up to basket 3-min move": ("lag3", 1, "fol", 4, 5, "ALTS"),
          "H2 fade the implied outlier": ("dz_mid", 1, "fad", 4, 5, "ALL"),
          "H3 majority agreement: bet coins with the majority": ("agree", 2, "fol", 4, 5, "ALL"),
          "H4 previous-window basket result continues": ("prevres", 2, "fol", 1, 0, "ALL"),
          "H5 alts catch up to BTC/ETH move since open": ("leadgap", 1, "fol", 4, 5, "ALTS")}
    res_["a_priori"] = {}
    for h, (nm, ci, kd, b, w, g) in AP.items():
        i = cid(SIGN.index(nm), ci, KINDS.index(kd), b, w) + GROUPS.index(g)
        st = stats(Mp[i], Mn[i]); st["rule"] = decode(i); st["with_1c_t"] = stats(Mp[i], Mn[i], 0.01)["t"]
        res_["a_priori"][h] = st
        log(f"  a-priori {h}: {st['bets']} bets {st['cents_per_bet']:+.2f}c/bet t {st['t']} halves "
            f"{st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f}")
    # walk-forward top-K portfolios
    res_["topk"] = {}
    for K in (1, 3, 5, 10):
        dd, nb = topk(Mp, Mn, K)
        st = stats(dd, nb); st["with_1c_t"] = stats(dd, nb, 0.01)["t"]
        res_["topk"][K] = st
        log(f"  top{K}: {st['bets_per_day']} bets/day {st['cents_per_bet']:+.2f}c t {st['t']} halves "
            f"{st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} last10 {st['last10_usd']} maxDD {st['max_drawdown']}")
    # single-config pass test, forward and time-reversed
    cand, npass = pass_test(Mp, Mn)
    res_["n_pass_forward"] = npass
    res_["chosen_most_days"] = cand[:60]
    log(f"FORWARD pass test: {npass} configs pass; {len(cand)} chosen on > half the OOS days")
    for c in cand[:15]:
        e = stats(Mp[c["id"], :WARM], Mn[c["id"], :WARM])
        c["first_14_days_not_blind"] = {k: e[k] for k in ("bets", "cents_per_bet", "t")}
        log(f"  {'PASS' if c['passes'] else 'fail'} {c['rule']} chosen {c['days_chosen']} bets {c['bets']} "
            f"{c['cents_per_bet']:+.2f}c t {c['t']} halves {c['first_half_usd_day']:+.3f}/{c['second_half_usd_day']:+.3f} "
            f"last10 {c['last10_usd']} 1c {c['with_1c_extra']['cents_per_bet']:+.2f}c | first14 {e['bets']}b {e['cents_per_bet']:+.2f}c")
    Mp_r, Mn_r = Mp[:, ::-1].copy(), Mn[:, ::-1].copy()
    cand_r, npass_r = pass_test(Mp_r, Mn_r)
    res_["n_pass_reversed_time"] = npass_r
    res_["reversed_passers"] = [c for c in cand_r if c["passes"]][:30]
    fwd_ids = {c["id"] for c in cand if c["passes"]}
    res_["passers_in_both_directions"] = sorted(fwd_ids & {c["id"] for c in cand_r if c["passes"]})
    log(f"REVERSED-time pass test (select on later days, score earlier): {npass_r}; in both: {len(res_['passers_in_both_directions'])}")
    # nulls
    rng = np.random.default_rng(11)
    nulls = {"sign_flip": [], "demeaned_bootstrap": [], "sign_flip_reversed": []}
    rate = (Mp.sum(1, dtype=np.float64) / np.maximum(Mn.sum(1, dtype=np.float64), 1)).astype(np.float32)
    for r in range(NNULL):
        sg = rng.choice([-1.0, 1.0], ND).astype(np.float32)
        nulls["sign_flip"].append(pass_test(Mp * sg[None, :], Mn, full=False)[1])
        nulls["sign_flip_reversed"].append(pass_test((Mp * sg[None, :])[:, ::-1].copy(), Mn_r, full=False)[1])
        perm = rng.integers(0, ND, ND)
        M0 = (Mp - Mn * rate[:, None])[:, perm]
        nulls["demeaned_bootstrap"].append(pass_test(M0, Mn[:, perm], full=False)[1])
        log(f"  null {r+1}/{NNULL}: sign-flip {nulls['sign_flip'][-1]} (reversed {nulls['sign_flip_reversed'][-1]}), "
            f"demeaned bootstrap {nulls['demeaned_bootstrap'][-1]}")
    res_["nulls"] = nulls
    for k, vv in nulls.items():
        res_[f"null_{k}_median"] = float(np.median(vv))
        res_[f"null_{k}_p_ge_observed"] = round(float(np.mean(np.array(vv) >= (npass_r if 'reversed' in k else npass))), 3)
    json.dump(res_, open(OUT / "results.json", "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    log("wrote results.json")


if __name__ == "__main__":
    main()
