"""Overnight search (Dec 1 2026): ~1.5 M NEW deterministic rule candidates on all 9 Kalshi 15-minute crypto series,
scored as ADD-ONS to what is live now, chosen walk-forward, judged on unseen days only.

Research only: nothing here is read by the live bot.

    PANEL_CACHE=/path/pan.pkl nice -n 19 python3 research/overnight_search/search.py
        -> research/overnight_search/results.json  (+ results.txt log on stdout)

Accounting (per 1 contract): taker at the side's ask (YES = yes_ask, NO = 1 - yes_bid) in the FIRST minute of the
window where the rule's conditions hold, Kalshi fee edge.fee, side price 5-95c, one bet per market, settle at result.
Add-on: a candidate's bet counts only in markets where NEITHER the live edge model (NEAR/SOL/XRP, thr 0.04, minutes
4-13, walk-forward predictions from edge.walk_predict) NOR the two live rules (fv_tau:KXZEC15M:10, fv_jump:KXSOL15M:2)
bet. The rule still "fires" in such markets (counted as overlap) but earns nothing there.
Days: the edge model's walk-forward test days (complete days only).

Candidates = (coin, condition, side, side-price band, minute window):
  singles: 9 coins x ~440 conditions x 2 sides x 11 bands x 12 windows
  pairs  : 9 coins x ~1,390 pairs of tail conditions (different features) x 2 sides x 4 bands x 4 windows
  Conditions use FIXED cut points (no data-driven quantiles), on: cross-coin lead/lag (BTC/ETH spot moves 1/3 min,
  their gap to this coin's own move, the BTC Kalshi market's mid moves and their gap to this market's), own momentum
  / reversal (1/3/5-minute moves, move since open, previous window), distance to strike in vol units, vol fair value
  minus mid, the mid's 1/3-minute change and its lag vs the fair value's change, spread, quote staleness, hour,
  weekend, vol regime, the edge model's walk-forward edge for the side at a per-coin threshold (all 9 coins), and the
  bare price band x minute x side cells (favourite / long-shot bias).

Walk-forward selection: for test day i >= WARM, rank candidates by day-level t over test days 0..i-1 (days without
bets count 0; >= MIN_PRIOR prior bets); top-K (K=1,3,5,10) or every candidate with prior t >= 3. Pool the chosen
candidates' bets on day i (one bet per market: earliest minute, then better rank). Score day i only.
"""
import importlib.util
import json
import math
import os
import pickle
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kalshi15m import edge as E          # noqa: E402
from kalshi15m import lab3               # noqa: E402
from kalshi15m.strategies import ndtr    # noqa: E402

OUT = Path(__file__).resolve().parent
T0 = time.time()
CACHE = os.environ.get("PANEL_CACHE")
WORKERS = min(2, int(os.environ.get("WORKERS", 2)))
WARM, MIN_PRIOR, T_FIXED, KS = 14, 30, 3.0, (1, 3, 5, 10)
LIVE_MODEL = ["KXNEAR15M", "KXSOL15M", "KXXRP15M"]
MIN = np.arange(1, 15)
np.seterr(all="ignore")

_spec = importlib.util.spec_from_file_location("fv_addons_test", ROOT / "research" / "fv_addons" / "test.py")
FVA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FVA)
LIVE_RULES = FVA.LIVE_RULES

# ----------------------------------------------------------------------------- grid definition
W_SINGLE = [(1, 3), (4, 6), (7, 9), (10, 12), (13, 14), (1, 7), (8, 14), (4, 13), (1, 14), (2, 5), (10, 14), (6, 10)]
B_SINGLE = [(5, 15), (15, 30), (30, 50), (50, 70), (70, 85), (85, 96), (5, 30), (30, 70), (70, 96), (5, 96), (20, 80)]
W_PAIR = [(1, 7), (8, 14), (4, 13), (1, 14)]
B_PAIR = [(5, 30), (30, 70), (70, 96), (5, 96)]           # side ask in cents: lo <= c < hi

ZC = [-2, -1, -0.5, 0.5, 1, 2]
PC = [-0.10, -0.05, -0.02, 0.02, 0.05, 0.10]
FEATS = {   # name: (cuts, family, pair tails (lo-tail upper bound, hi-tail lower bound))
    "own1": (ZC, "momentum", (-1, 1)), "own3": (ZC, "momentum", (-1, 1)), "own5": (ZC, "momentum", (-1, 1)),
    "zown": (ZC, "momentum", (-1, 1)), "prevz": (ZC, "momentum", (-1, 1)),
    "dmid1": (PC, "momentum", (-0.02, 0.02)), "dmid3": (PC, "momentum", (-0.05, 0.05)),
    "btc1": (ZC, "leadlag", (-1, 1)), "btc3": (ZC, "leadlag", (-1, 1)), "eth1": (ZC, "leadlag", (-1, 1)),
    "eth3": (ZC, "leadlag", (-1, 1)), "lag1": (ZC, "leadlag", (-1, 1)), "lag3": (ZC, "leadlag", (-1, 1)),
    "kl1": (PC, "leadlag", (-0.02, 0.02)), "kl3": (PC, "leadlag", (-0.05, 0.05)), "klag1": (PC, "leadlag", (-0.02, 0.02)),
    "dist": (ZC, "distance", (-1, 1)), "gapq": ([-0.15, -0.08, -0.04, 0.04, 0.08, 0.15], "distance", (-0.08, 0.08)),
    "fvlag1": (PC, "distance", (-0.02, 0.02)),
    "spread": ([0.015, 0.025, 0.035, 0.055], "micro", None), "stale": ([0.5, 1.5, 2.5], "micro", None),
    "volreg": ([0.6, 0.8, 1.0, 1.25, 1.6], "volreg", (0.8, 1.25)),
}
EDGE_THR = [0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.10, 0.12]
HOUR_BLOCKS = [tuple(range(h, h + 4)) for h in range(0, 24, 4)]


def build_conditions():
    """-> singles [(name, family, spec)], pairable [(name, feature-group, spec)]. spec:
    ('f', feat, lo, hi): lo <= feat < hi;  ('h', hours);  ('w', 0/1);  ('e', thr): side edge >= thr;  ('a',): always."""
    singles, pairable = [("always", "base", ("a",))], []
    for f, (cuts, fam, tails) in FEATS.items():
        ext = [-np.inf] + list(cuts) + [np.inf]
        for lo, hi in zip(ext[:-1], ext[1:]):
            singles.append((f"{f}[{lo},{hi})", fam, ("f", f, lo, hi)))
        for c in cuts:
            singles.append((f"{f}<{c}", fam, ("f", f, -np.inf, c)))
            singles.append((f"{f}>={c}", fam, ("f", f, c, np.inf)))
        if tails:
            pairable.append((f"{f}<{tails[0]}", f, ("f", f, -np.inf, tails[0])))
            pairable.append((f"{f}>={tails[1]}", f, ("f", f, tails[1], np.inf)))
    pairable += [("spread<1.5c", "spread", ("f", "spread", -np.inf, 0.015)),
                 ("spread>=3.5c", "spread", ("f", "spread", 0.035, np.inf)),
                 ("stale=0", "stale", ("f", "stale", -np.inf, 0.5)), ("stale>=2", "stale", ("f", "stale", 1.5, np.inf))]
    for h in range(24):
        singles.append((f"hour={h}", "time", ("h", (h,))))
    for hb in HOUR_BLOCKS:
        singles.append((f"hour{hb[0]}-{hb[-1]}", "time", ("h", hb)))
        pairable.append((f"hour{hb[0]}-{hb[-1]}", "hour", ("h", hb)))
    for w in (0, 1):
        singles.append((f"weekend={w}", "time", ("w", w)))
        pairable.append((f"weekend={w}", "weekend", ("w", w)))
    for t in EDGE_THR:
        singles.append((f"edge>={t:.2f}", "edge", ("e", t)))
    pairable += [("edge>=0.00", "edge", ("e", 0.0)), ("edge>=0.03", "edge", ("e", 0.03))]
    pairs = [(a, b) for a in range(len(pairable)) for b in range(a + 1, len(pairable))
             if pairable[a][1] != pairable[b][1]]
    return singles, pairable, pairs


SINGLES, PAIRABLE, PAIRS = build_conditions()
NS_BLOCK = len(SINGLES) * 2 * len(B_SINGLE) * len(W_SINGLE)
NP_BLOCK = len(PAIRS) * 2 * len(B_PAIR) * len(W_PAIR)
S_COIN = NS_BLOCK + NP_BLOCK
FAMNAMES = ["base", "momentum", "leadlag", "distance", "micro", "volreg", "time", "edge", "pair"]


def decode(cid, coins):
    """config id -> dict(coin, kind, cond, side, band, window, family)."""
    ci, r = divmod(int(cid), S_COIN)
    if r < NS_BLOCK:
        c, r2 = divmod(r, 2 * len(B_SINGLE) * len(W_SINGLE))
        s, r3 = divmod(r2, len(B_SINGLE) * len(W_SINGLE))
        b, w = divmod(r3, len(W_SINGLE))
        return {"coin": coins[ci], "kind": "single", "cond": [SINGLES[c][0]], "family": SINGLES[c][1],
                "side": "YES" if s == 0 else "NO", "band_c": B_SINGLE[b], "minutes": W_SINGLE[w], "ci": c}
    r -= NS_BLOCK
    c, r2 = divmod(r, 2 * len(B_PAIR) * len(W_PAIR))
    s, r3 = divmod(r2, len(B_PAIR) * len(W_PAIR))
    b, w = divmod(r3, len(W_PAIR))
    a, bb = PAIRS[c]
    return {"coin": coins[ci], "kind": "pair", "cond": [PAIRABLE[a][0], PAIRABLE[bb][0]], "family": "pair",
            "side": "YES" if s == 0 else "NO", "band_c": B_PAIR[b], "minutes": W_PAIR[w], "ci": c}


def family_codes():
    f = np.empty(S_COIN, np.int8)
    per = 2 * len(B_SINGLE) * len(W_SINGLE)
    for c, (_, fam, _) in enumerate(SINGLES):
        f[c * per:(c + 1) * per] = FAMNAMES.index(fam)
    f[NS_BLOCK:] = FAMNAMES.index("pair")
    return f


# ----------------------------------------------------------------------------- data
def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


CD = {}        # coin -> per-market x minute arrays on the test-day markets (built before forking)
CDE = {}       # same for the markets BEFORE the test window (blind early-period check)


def build(pan):
    R = E.rows(pan)
    p, tdays = E.walk_predict(R, log=lambda *a: None)
    # complete days only (the last stored day can be partial)
    cnt = np.array([(R["day"] == d).sum() for d in tdays])
    if cnt[-1] < 0.9 * np.median(cnt):
        log(f"dropping partial last day {time.strftime('%Y-%m-%d', time.gmtime(int(tdays[-1]) * 86400))}")
        tdays = tdays[:-1]
    mb = E.bets(R, p)
    mb = E._sub(mb, np.isin(mb["coin"], LIVE_MODEL) & np.isin(mb["day"], tdays))
    model = E.summary(mb, tdays)
    side, _, _, _ = E.pick(p, R["ya"], R["yb"], E.THR)
    hit = (side != 0) & (R["j"] >= E.START) & (R["j"] <= E.END) & np.isfinite(p) & np.isin(R["coin"], LIVE_MODEL) \
        & np.isin(R["day"], tdays)
    tpos = {int(d): i for i, d in enumerate(tdays)}
    coins = list(pan)
    ref_idx = {c: {int(o): i for i, o in enumerate(pan[c]["open_ts"])} for c in ("KXBTC15M", "KXETH15M")}
    base = {}
    for c in coins:            # own per-market arrays (full panel) used for leaders too
        P = pan[c]["P"]
        g = lambda k: np.asarray(P[k], float)
        v = g("vol1m")
        ya, yb = g("yes_ask"), g("yes_bid")
        mid = (ya + yb) / 2
        dm1 = np.full_like(mid, np.nan)
        dm1[:, 1:] = mid[:, 1:] - mid[:, :-1]
        dm3 = np.full_like(mid, np.nan)
        dm3[:, 3:] = mid[:, 3:] - mid[:, :-3]
        base[c] = {"own1": g("r1") / v, "own3": g("r3") / (v * math.sqrt(3)), "dmid1": dm1, "dmid3": dm3}
    n_live = 0
    for c in coins:
        d = pan[c]
        P = d["P"]
        day = d["open_ts"] // 86400
        di = np.array([tpos.get(int(x), -1) for x in day])
        live = np.zeros(len(day), bool)
        live[np.unique(R["m"][hit & (R["coin"] == c)])] = True
        n_live += live.sum()
        ctx = lab3.Ctx(c, FVA._Pan(d))
        rlive = np.zeros(len(day), bool)          # live-rule markets on every stored day
        for rid, (fam, rc, cfg) in LIVE_RULES.items():
            if rc == c:
                m, _, _, _ = FVA.rule_bets(ctx, fam, cfg, np.zeros(len(day), bool), np.zeros(len(day), int))
                rlive[m] = True
        live |= rlive
        pp = np.full((len(day), 14), np.nan)
        rc = R["coin"] == c
        pp[R["m"][rc], R["j"][rc] - 1] = p[rc]
        sel = np.nonzero(di >= 0)[0]
        CD[c] = make_cd(c, d, sel, live, di, pp, base, ref_idx)
        sel_e = np.nonzero(day < tdays[0])[0]           # before the test window: never used for selection
        CDE[c] = make_cd(c, d, sel_e, rlive, (day - day.min()).astype(int), pp, base, ref_idx)
        CDE[c]["day"] = day[sel_e]
        log(f"  {c}: {len(sel)} test-day markets, {int(live[sel].sum())} in live-set markets")
    assert n_live == model["bets"], (n_live, model["bets"])
    return tdays, model, coins


def make_cd(c, d, sel, live, di, pp_full, base, ref_idx):
    """Per-market x minute arrays (features, quotes, P&L per side, edge per side) for markets `sel` of coin c."""
    P = d["P"]
    g = lambda k: np.asarray(P[k], float)[sel]
    ya, yb = g("yes_ask"), g("yes_bid")
    mid = (ya + yb) / 2
    v, spot, strike = g("vol1m"), g("spot"), g("strike")
    x = np.log(spot / strike)
    tau = (15 - MIN)[None, :].astype(float)
    dist = x / (v * np.sqrt(tau))
    q = ndtr(dist)
    F = {"own1": g("r1") / v, "own3": g("r3") / (v * math.sqrt(3)), "own5": g("r5") / (v * math.sqrt(5)),
         "zown": x / (v * np.sqrt(MIN[None, :].astype(float))), "prevz": g("prev_ret") / (v * math.sqrt(15)),
         "dist": dist, "gapq": q - mid, "spread": ya - yb, "volreg": v / g("vol240")}
    b = base[c]
    F["dmid1"], F["dmid3"] = b["dmid1"][sel], b["dmid3"][sel]
    dq = np.full_like(q, np.nan)
    dq[:, 1:] = q[:, 1:] - q[:, :-1]
    F["fvlag1"] = dq - F["dmid1"]
    st = np.zeros_like(mid)
    run = np.ones_like(mid, bool)
    for k in (1, 2, 3):
        eq = np.zeros_like(run)
        eq[:, k:] = mid[:, k:] == mid[:, :-k]
        run &= eq
        st += run
    F["stale"] = st
    ots = d["open_ts"][sel]
    L1 = "KXETH15M" if c == "KXBTC15M" else "KXBTC15M"
    L2 = "KXBTC15M" if c == "KXETH15M" else "KXETH15M"

    def lead(L, k):
        idx = np.array([ref_idx[L].get(int(o), -1) for o in ots])
        out = np.full((len(ots), 14), np.nan)
        ok = idx >= 0
        out[ok] = base[L][k][idx[ok]]
        return out
    F["btc1"], F["btc3"] = lead(L1, "own1"), lead(L1, "own3")
    F["eth1"], F["eth3"] = lead(L2, "own1"), lead(L2, "own3")
    F["lag1"], F["lag3"] = F["btc1"] - F["own1"], F["btc3"] - F["own3"]
    F["kl1"], F["kl3"] = lead(L1, "dmid1"), lead(L1, "dmid3")
    F["klag1"] = F["kl1"] - F["dmid1"]
    pp = pp_full[sel]
    na = 1 - yb
    valid = np.isfinite(ya) & np.isfinite(yb) & (mid >= 0.04) & (mid <= 0.96)
    res = (np.asarray(d["result"])[sel] == 1).astype(float)[:, None]
    cents = {0: np.round(ya * 100), 1: np.round(na * 100)}
    pnl = {0: res - ya - E.fee(ya), 1: (1 - res) - na - E.fee(na)}
    edge = {0: pp - ya - E.fee(ya), 1: (1 - pp) - na - E.fee(na)}
    hour = g("hour")
    wkd = (g("dow") >= 5)
    return {"F": F, "valid": valid, "cents": cents, "pnl": pnl, "edge": edge, "hour": hour, "wkd": wkd,
             "di": di[sel].astype(np.int64), "live": live[sel], "M": len(sel), "ots": ots}


def cmask(cd, spec, side):
    k = spec[0]
    if k == "a":
        return np.ones((cd["M"], 14), bool)
    if k == "f":
        f = cd["F"][spec[1]]
        return (f >= spec[2]) & (f < spec[3])
    if k == "h":
        return np.isin(cd["hour"], spec[1])
    if k == "w":
        return cd["wkd"] == bool(spec[1])
    if k == "e":
        return cd["edge"][side] >= spec[1] - 1e-12
    raise ValueError(spec)


def side_band(cd, side, bands):
    c = cd["cents"][side]
    ok = cd["valid"] & np.isfinite(c)
    return np.stack([ok & (c >= lo) & (c < hi) for lo, hi in bands])          # (B, M, 14)


def first_hits(mask, windows):
    """mask (B, M, 14) -> F (B, M, W) first minute index >= a-1, H hit within window."""
    nxt = np.full(mask.shape[:-1] + (15,), 99, np.int16)
    for j in range(13, -1, -1):
        nxt[..., j] = np.where(mask[..., j], j, nxt[..., j + 1])
    A = np.array([a - 1 for a, _ in windows])
    Bd = np.array([b - 1 for _, b in windows])
    F = nxt[..., A]
    H = F <= Bd
    return F, H


# ----------------------------------------------------------------------------- batch scoring (worker)
def score_coin(args):
    c, ND = args
    cd = CD[c]
    M = cd["M"]
    di, live = cd["di"], cd["live"]
    out_p = np.zeros((S_COIN, ND), np.float32)
    out_n = np.zeros((S_COIN, ND), np.int16)
    ovl = np.zeros(S_COIN, np.int32)
    raw = np.zeros(S_COIN, np.int32)
    SB = {s: side_band(cd, s, B_SINGLE) for s in (0, 1)}
    PB = {s: side_band(cd, s, B_PAIR) for s in (0, 1)}
    cnt = np.where(live, 0.0, 1.0)

    def block(mask, pn, nb, nw, off):
        F, H = first_hits(mask, W_SINGLE if nw == len(W_SINGLE) else W_PAIR)       # (B, M, W)
        Fc = np.minimum(F, 13).astype(np.int64)
        val = np.take_along_axis(pn[None], Fc, axis=2)
        val = np.where(H, val, 0.0) * cnt[None, :, None]
        cfg = (np.arange(nb)[:, None, None] * nw + np.arange(nw)[None, None, :])     # (B,1,W)
        key = (np.broadcast_to(cfg, H.shape) * ND + di[None, :, None]).ravel()
        n = nb * nw
        out_p[off:off + n] = np.bincount(key, weights=val.ravel(), minlength=n * ND).reshape(n, ND)
        out_n[off:off + n] = np.bincount(key, weights=(H * cnt[None, :, None]).ravel(), minlength=n * ND).reshape(n, ND)
        raw[off:off + n] = H.sum(1).ravel()
        ovl[off:off + n] = (H & live[None, :, None]).sum(1).ravel()

    off = 0
    nb, nw = len(B_SINGLE), len(W_SINGLE)
    for ci, (_, _, spec) in enumerate(SINGLES):
        for s in (0, 1):
            m = cmask(cd, spec, s)
            block(SB[s] & m[None], cd["pnl"][s], nb, nw, off)
            off += nb * nw
    assert off == NS_BLOCK
    nb, nw = len(B_PAIR), len(W_PAIR)
    pm = {}
    for s in (0, 1):
        pm[s] = [cmask(cd, spec, s) for _, _, spec in PAIRABLE]
    for a, b in PAIRS:
        for s in (0, 1):
            block(PB[s] & (pm[s][a] & pm[s][b])[None], cd["pnl"][s], nb, nw, off)
            off += nb * nw
    assert off == S_COIN
    return c, out_p, out_n, ovl, raw


# ----------------------------------------------------------------------------- single-config evaluation
def eval_cfg(cid, coins, src=None):
    """-> arrays (test-day index, market, minute, pnl) of the counted (add-on) bets of one config."""
    d = decode(cid, coins)
    cd = (src or CD)[d["coin"]]
    s = 0 if d["side"] == "YES" else 1
    if d["kind"] == "single":
        m = cmask(cd, SINGLES[d["ci"]][2], s)
    else:
        a, b = PAIRS[d["ci"]]
        m = cmask(cd, PAIRABLE[a][2], s) & cmask(cd, PAIRABLE[b][2], s)
    mask = side_band(cd, s, [d["band_c"]]) & m[None]
    F, H = first_hits(mask, [d["minutes"]])
    F, H = F[0, :, 0], H[0, :, 0] & ~cd["live"]
    mk = np.nonzero(H)[0]
    j = F[mk].astype(np.int64)
    return cd["di"][mk], mk, j + 1, cd["pnl"][s][mk, j]


def tstat(dd):
    return FVA.tstat(dd)


def stats(dd, nb, extra=0.0):
    dd = np.asarray(dd, float) - extra * np.asarray(nb, float)
    return FVA.stats(dd, nb)


def pass_test(Mp, Mn, OV, RAW, ND, coins, full=True):
    """Single-config test. A config is 'chosen' on OOS day i if it is in the top 10 or has prior t >= 3 that day;
    scored on the days chosen (other days count 0). PASS: chosen on > half the OOS days, t >= 2.5, both halves > 0,
    last 10 days >= 0, >= 100 bets, < 50% of its raw signals in live-set markets."""
    nd = ND - WARM
    sel_days = {}
    S = Mp.shape[0]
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
                    sel_days.setdefault(c, np.zeros(nd, bool))[i - WARM] = True
        x = Mp[:, i].astype(np.float64)
        s1 += x
        s2 += x * x
        nn += Mn[:, i]
    cand, most, npass = [], [], 0
    for c, m in sel_days.items():
        if not full and m.sum() <= nd / 2:
            continue
        dd = np.where(m, Mp[c, WARM:], 0.0)
        nb = np.where(m, Mn[c, WARM:], 0)
        st = stats(dd, nb)
        ovl = round(float(OV[c] / max(RAW[c], 1)), 2)
        ok = bool(m.sum() > nd / 2 and st["t"] >= 2.5 and st["first_half_usd_day"] > 0 and st["second_half_usd_day"] > 0
                  and st["last10_usd"] >= 0 and st["bets"] >= 100 and ovl < 0.5)
        npass += ok
        if not full:
            continue
        st["id"] = int(c)
        st["rule"] = decode(c, coins)
        st["rule"].pop("ci")
        st["rule_text"] = fmt_cfg(st["rule"])
        st["days_chosen"] = int(m.sum())
        st["full_oos_unconditional"] = {kk: v for kk, v in stats(Mp[c, WARM:], Mn[c, WARM:]).items()
                                        if kk in ("bets", "cents_per_bet", "usd_per_day", "t", "first_half_usd_day",
                                                  "second_half_usd_day", "last10_usd")}
        st["overlap_with_live_set"] = ovl
        st["passes"] = ok
        if ok:
            st1 = stats(dd, nb, extra=0.01)
            st["with_1c_extra_cost"] = {kk: st1[kk] for kk in ("cents_per_bet", "usd_per_day", "t", "first_half_usd_day",
                                                             "second_half_usd_day", "last10_usd", "bets")}
            st["with_1c_extra_cost"]["passes"] = bool(st1["t"] >= 2.5 and st1["first_half_usd_day"] > 0
                                                      and st1["second_half_usd_day"] > 0 and st1["last10_usd"] >= 0)
        cand.append(st)
        if m.sum() > nd / 2:
            most.append(st)
    cand.sort(key=lambda s: (-s["days_chosen"], -s["t"]))
    return cand, most, npass



# ----------------------------------------------------------------------------- main
def main():
    if CACHE and Path(CACHE).exists():
        pan = pickle.load(open(CACHE, "rb"))
    else:
        pan = E.load_panels(log=lambda *a: None)
        if CACHE:
            pickle.dump(pan, open(CACHE, "wb"), protocol=4)
    log("panels loaded")
    tdays, model, coins = build(pan)
    del pan
    ND = len(tdays)
    fmt = lambda d: time.strftime("%Y-%m-%d", time.gmtime(int(d) * 86400))
    S = S_COIN * len(coins)
    res = {"settings": {"warm_days": WARM, "min_prior_bets": MIN_PRIOR, "t_fixed": T_FIXED, "ks": KS,
                        "live_model_coins": LIVE_MODEL, "live_rules": list(LIVE_RULES), "thr": E.THR,
                        "windows_single": W_SINGLE, "bands_single_cents": B_SINGLE, "windows_pair": W_PAIR,
                        "bands_pair_cents": B_PAIR, "n_single_conditions": len(SINGLES),
                        "n_pairable_conditions": len(PAIRABLE), "n_pairs": len(PAIRS),
                        "features": {k: {"cuts": v[0], "family": v[1]} for k, v in FEATS.items()},
                        "edge_thresholds": EDGE_THR},
           "test_days": [fmt(tdays[0]), fmt(tdays[-1]), ND], "oos_days": [fmt(tdays[WARM]), fmt(tdays[-1]), ND - WARM],
           "configs_evaluated": S, "configs_per_coin": S_COIN, "singles_per_coin": NS_BLOCK, "pairs_per_coin": NP_BLOCK,
           "luck_benchmark_sqrt_2lnS": round(math.sqrt(2 * math.log(S)), 2), "edge_model_live_coins": model}
    log(f"{ND} test days {fmt(tdays[0])}..{fmt(tdays[-1])}; {S:,} configs ({S_COIN:,}/coin: {NS_BLOCK:,} singles, "
        f"{NP_BLOCK:,} pairs); luck benchmark {res['luck_benchmark_sqrt_2lnS']}")
    log(f"live model N/S/X: {model['per_day']}/day {model['cents_per_bet']:+.2f}c ${model['usd_per_day']:+.2f}/day t {model['t']}")

    Mp = np.zeros((S, ND), np.float32)
    Mn = np.zeros((S, ND), np.int16)
    OV = np.zeros(S, np.int32)
    RAW = np.zeros(S, np.int32)
    with get_context("fork").Pool(WORKERS, initializer=os.nice, initargs=(19,)) as pool:
        for c, p_, n_, o_, r_ in pool.imap_unordered(score_coin, [(c, ND) for c in coins]):
            i = coins.index(c)
            sl = slice(i * S_COIN, (i + 1) * S_COIN)
            Mp[sl], Mn[sl], OV[sl], RAW[sl] = p_, n_, o_, r_
            log(f"  scored {c}")
    FAM = np.tile(family_codes(), len(coins))
    COINI = np.repeat(np.arange(len(coins)), S_COIN)
    res["configs_with_any_bet"] = int((Mn.sum(1) > 0).sum())
    log(f"{res['configs_with_any_bet']:,} configs place at least one add-on bet")

    # sanity: eval_cfg reproduces the batch matrix for a few random configs
    rng = np.random.default_rng(1)
    for cid in rng.choice(np.nonzero(Mn.sum(1) > 0)[0], 20, replace=False):
        di, mk, j, pn = eval_cfg(cid, coins)
        assert len(pn) == Mn[cid].sum(), (cid, len(pn), Mn[cid].sum())
        assert abs(pn.sum() - Mp[cid].sum()) < 1e-3, (cid, pn.sum(), Mp[cid].sum())
    log("sanity check passed (single-config evaluation == batch matrix)")

    # ---------------------------------------------------------------- walk-forward
    s1 = np.zeros(S)
    s2 = np.zeros(S)
    nn = np.zeros(S)
    for i in range(WARM):
        x = Mp[:, i].astype(float)
        s1 += x
        s2 += x * x
        nn += Mn[:, i]
    cache = {}

    def bets_of(cid):
        if cid not in cache:
            cache[cid] = eval_cfg(cid, coins)
        return cache[cid]

    def pooled(i, chosen, rank):
        rows = []
        for cid in chosen:
            di, mk, j, pn = bets_of(int(cid))
            k = di == i
            if k.any():
                rows.append((np.full(k.sum(), COINI[cid]), mk[k], j[k], np.full(k.sum(), rank[cid]), pn[k]))
        if not rows:
            return 0.0, 0
        cc, mk, jj, rk, pn = (np.concatenate(z) for z in zip(*rows))
        o = np.lexsort((rk, jj, mk, cc))
        key = cc[o].astype(np.int64) * 10 ** 7 + mk[o]
        _, first = np.unique(key, return_index=True)
        return float(pn[o][first].sum()), int(len(first))

    procs = {f"top{k}": ("all", k) for k in KS}
    procs["t>=3"] = ("all", None)
    for f in FAMNAMES:                                      # secondary diagnostics, one per family
        procs[f"fam:{f}:top5"] = (f, 5)
    nd = ND - WARM
    daily = {k: np.zeros(nd) for k in procs}
    nbets = {k: np.zeros(nd) for k in procs}
    chosen_days = {k: {} for k in procs}
    nsel_fixed = []
    famidx = {f: np.nonzero(FAM == FAMNAMES.index(f))[0] for f in FAMNAMES}
    for i in range(WARM, ND):
        mu = s1 / i
        var = (s2 - i * mu ** 2) / (i - 1)
        t = np.where(var > 1e-12, mu / np.sqrt(np.maximum(var, 1e-12)) * math.sqrt(i), 0.0)
        t = np.where(nn >= MIN_PRIOR, t, -np.inf)
        rank = {}
        for k, (fam, K) in procs.items():
            if fam == "all" and K is not None:
                ch = np.argpartition(-t, K)[:K]
                ch = ch[np.argsort(-t[ch])]
            elif K is None:
                ch = np.nonzero(t >= T_FIXED)[0]
                ch = ch[np.argsort(-t[ch])]
                nsel_fixed.append(len(ch))
            else:
                ix = famidx[fam]
                tt = t[ix]
                ch = ix[np.argsort(-tt)[:K]]
            ch = ch[np.isfinite(t[ch])]
            rk = {int(c): r for r, c in enumerate(ch)}
            for c in ch:
                chosen_days[k][int(c)] = chosen_days[k].get(int(c), 0) + 1
            daily[k][i - WARM], nbets[k][i - WARM] = pooled(i, ch, rk)
        x = Mp[:, i].astype(float)
        s1 += x
        s2 += x * x
        nn += Mn[:, i]
        if (i - WARM) % 10 == 0:
            log(f"  WF day {i - WARM + 1}/{nd}: t>=3 picks {nsel_fixed[-1]}; top1 t {t.max():.2f}; cache {len(cache)}")

    # sanity: top1's pooled pnl equals the chosen config's matrix entry
    res["walk_forward"] = {}
    for k in procs:
        st = stats(daily[k], nbets[k])
        st1 = stats(daily[k], nbets[k], extra=0.01)
        st["with_1c_extra_cost"] = {kk: st1[kk] for kk in ("cents_per_bet", "usd_per_day", "t", "first_half_usd_day",
                                                         "second_half_usd_day", "last10_usd")}
        cdays = chosen_days[k]
        top = sorted(cdays.items(), key=lambda z: -z[1])[:8]
        st["most_chosen"] = [(fmt_cfg(decode(c, coins)), n) for c, n in top]
        st["distinct_configs_chosen"] = len(cdays)
        if k == "t>=3":
            st["configs_chosen_per_day_min_mean_max"] = [int(min(nsel_fixed)), round(float(np.mean(nsel_fixed)), 1),
                                                         int(max(nsel_fixed))]
        res["walk_forward"][k] = st
        log(f"  WF {k:16s} {st['bets_per_day']:6.1f}/day {st['cents_per_bet']:+6.2f}c ${st['usd_per_day']:+.3f}/day "
            f"t {st['t']:5.2f} halves {st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} "
            f"last10 ${st['last10_usd']:+.2f} maxDD ${st['max_drawdown']:.2f} ({len(cdays)} configs used)")
    res["daily_oos"] = {k: [round(float(x), 3) for x in v] for k, v in daily.items()}

    # ---------------------------------------------------------------- single-config pass test
    cand, most, _ = pass_test(Mp, Mn, OV, RAW, ND, coins, full=True)
    nd = ND - WARM
    res["n_ever_chosen"] = len(cand)
    res["n_chosen_on_most_days"] = len(most)
    res["luck_benchmark_for_most_chosen"] = round(math.sqrt(2 * math.log(max(len(most), 2))), 2)
    passing = [c for c in cand if c["passes"]]
    # distinct bet streams (identical OOS daily P&L = the same bets written two ways)
    seen, distinct = {}, []
    for c in passing:
        k = tuple(np.round(Mp[c["id"], WARM:], 4))
        if k not in seen:
            seen[k] = c["id"]
            distinct.append(c)
        else:
            c["same_bets_as"] = int(seen[k])
    res["n_passing_configs"] = len(passing)
    res["n_passing_distinct_bet_streams"] = len(distinct)
    log(f"{len(cand)} configs ever chosen (top10 or t>=3); {len(most)} on > half the OOS days; "
        f"{len(passing)} pass every test ({len(distinct)} distinct bet streams)")
    # blind early-period check of each passer: markets BEFORE the test window (never used to choose anything;
    # no edge-model predictions there, so edge-conditioned rules cannot be checked; no exclusion of the model)
    for c in passing:
        di, mk, j, pn = eval_cfg(c["id"], coins, CDE)
        if "edge>=" in c["rule_text"]:
            c["early_period"] = "n/a (needs edge-model predictions)"
            continue
        cde = CDE[c["rule"]["coin"]]
        alld = np.unique(cde["day"])
        dd = np.array([pn[cde["day"][mk] == x].sum() for x in alld])
        nb = np.array([(cde["day"][mk] == x).sum() for x in alld])
        st = stats(dd, nb)
        c["early_period"] = {k: st[k] for k in ("days", "bets", "cents_per_bet", "usd_per_day", "t",
                                                "first_half_usd_day", "second_half_usd_day")}
        c["early_period"]["span"] = [time.strftime("%Y-%m-%d", time.gmtime(int(alld[0]) * 86400)),
                                     time.strftime("%Y-%m-%d", time.gmtime(int(alld[-1]) * 86400))]
    # the same coin / side / band / window WITHOUT the condition (does the condition add anything?)
    for c in passing:
        r = c["rule"]
        base_id = (coins.index(r["coin"]) * S_COIN
                   + ((0 * 2 + (0 if r["side"] == "YES" else 1)) * len(B_SINGLE) + B_SINGLE.index(tuple(r["band_c"])))
                   * len(W_SINGLE) + W_SINGLE.index(tuple(r["minutes"])))
        assert decode(base_id, coins)["cond"] == ["always"]
        st = stats(Mp[base_id, WARM:], Mn[base_id, WARM:])
        c["same_cell_without_condition_oos"] = {k: st[k] for k in ("bets", "cents_per_bet", "usd_per_day", "t",
                                                                    "first_half_usd_day", "second_half_usd_day")}
    corr = None
    if len(distinct) > 1:
        X = np.array([Mp[c["id"], WARM:] for c in distinct], float)
        corr = np.corrcoef(X)
        res["passing_distinct_mean_abs_corr"] = round(float(np.abs(corr[np.triu_indices(len(distinct), 1)]).mean()), 3)
    res["candidates_chosen_most"] = cand[:30]
    res["passing"] = passing
    for c in passing + [x for x in cand[:15] if not x["passes"]]:
        e = c.get("early_period")
        es = (f"early {e['bets']}b {e['cents_per_bet']:+.2f}c t {e['t']:.2f}" if isinstance(e, dict) else str(e))
        log(f"  {'PASS' if c['passes'] else 'fail'} {c['rule_text']:66s} chosen {c['days_chosen']:2d}/{nd} bets {c['bets']:4d} "
            f"{c['cents_per_bet']:+6.2f}c t {c['t']:5.2f} halves {c['first_half_usd_day']:+.3f}/{c['second_half_usd_day']:+.3f} "
            f"last10 {c['last10_usd']:+.2f} ovl {c['overlap_with_live_set']} 1c t {c.get('with_1c_extra_cost', {}).get('t', '-')} | {es}")
    # ---------------------------------------------------------------- null calibration of the pass test
    # How many configs pass the same test when no config has an edge? Two nulls that keep the cross-config
    # correlation of the 1.45 M configs: (a) each OOS/warm-up day's P&L of every config multiplied by the same
    # random sign; (b) every config's P&L recentred to zero mean per bet (keeps skew), then the days resampled with replacement (a
    # White reality-check style bootstrap).
    NNULL = int(os.environ.get("NNULL", 10))
    rng = np.random.default_rng(7)
    nulls = {"sign_flip": [], "demeaned_bootstrap": []}
    tot_p = Mp.sum(1, dtype=np.float64)
    tot_n = np.maximum(Mn.sum(1, dtype=np.float64), 1)
    for r in range(NNULL):
        sg = rng.choice([-1.0, 1.0], ND).astype(np.float32)
        _, _, npass = pass_test(Mp * sg[None, :], Mn, OV, RAW, ND, coins, full=False)
        nulls["sign_flip"].append(npass)
        perm = rng.integers(0, ND, ND)                    # days resampled WITH replacement
        M0 = (Mp - Mn * (tot_p / tot_n)[:, None].astype(np.float32))[:, perm]
        _, _, npass2 = pass_test(M0, Mn[:, perm], OV, RAW, ND, coins, full=False)
        del M0
        nulls["demeaned_bootstrap"].append(npass2)
        log(f"  null {r + 1}/{NNULL}: sign-flip {npass} pass, demeaned+bootstrap {npass2} pass")
    res["null_calibration_pass_counts"] = nulls
    res["null_calibration_note"] = "number of configs passing the single-candidate test in each null run (compare n_passing_configs)"
    # in-sample leaders over all test days (NOT a result: shows what luck looks like at this S)
    tot = Mn.sum(1)
    mu = Mp.astype(float).mean(1)
    sd = Mp.astype(float).std(1, ddof=1)
    tt = np.where((tot >= 100) & (sd > 0), mu / np.maximum(sd, 1e-12) * math.sqrt(ND), -9)
    res["in_sample_best_t_not_a_result"] = [(fmt_cfg(decode(c, coins)), round(float(tt[c]), 2), int(tot[c]))
                                            for c in np.argsort(-tt)[:15]]
    res["in_sample_t_quantiles_configs_with_100_bets"] = {q: round(float(np.quantile(tt[tt > -9], q)), 2)
                                                          for q in (0.5, 0.9, 0.99, 0.999, 1.0)}
    res["runtime_s"] = round(time.time() - T0)
    (OUT / "results.json").write_text(json.dumps(res, indent=1, default=str))
    log("written results.json")


def fmt_cfg(d):
    return (f"{d['coin'][2:-3]} {d['side']} min {d['minutes'][0]}-{d['minutes'][1]} ask {d['band_c'][0]}-"
            f"{min(d['band_c'][1], 95) if d['band_c'][1] == 96 else d['band_c'][1] - 1}c if {' & '.join(d['cond'])}")


if __name__ == "__main__":
    main()
