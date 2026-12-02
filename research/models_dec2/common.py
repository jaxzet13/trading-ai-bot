"""Shared data + scoring for research/models_dec2 (Dec 2 2026). Research only; nothing here is read by the live bot.

build() -> R: kalshi15m.edge.rows(panels) (the live model's flat table) plus extra MICROSTRUCTURE / regime columns,
every one computed from data known at the bet minute j (indices <= j of the per-market arrays; the minute-j candle
covers (open+60(j-1), open+60j], i.e. it is complete at the decision time; spot at minute j = close of the Coinbase
bar that ends at open+60j). Settlement/result is never used as a feature.

Scoring: one bet per market (first qualifying minute), price = side ask (+ edge.fee), pnl per contract.
"""
import math
import os
import pickle
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from kalshi15m import edge as E            # noqa: E402
from kalshi15m.strategies import ndtr      # noqa: E402

OUT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "research_cache" / "panels_dec2.pkl"
RCACHE = OUT / "_rows_cache.pkl"
np.seterr(all="ignore")
T0 = time.time()

MICRO = ["spread", "dspr1", "dmid1", "dmid3", "lag1", "lag3", "stale", "lvol", "lvol3", "gap1", "open_mid",
         "hsin", "hcos", "ask_dip", "bid_pop", "kl1", "kl3", "klag1", "fav", "btc60", "btc240", "minute"]


def log(*a):
    print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def _spot_series(coin):
    import csv
    ts, cl = [], []
    with open(ROOT / "data" / "kalshi15m" / "fwd" / f"{coin}_spot.csv") as f:
        for r in csv.DictReader(f):
            ts.append(int(float(r["ts"])))
            cl.append(float(r["close"]))
    ts, cl = np.array(ts), np.array(cl)
    o = np.argsort(ts)
    ts, cl = ts[o], cl[o]
    full = np.arange(ts.min(), ts.max() + 60, 60)
    idx = np.searchsorted(ts, full, side="right") - 1        # forward fill
    return full, cl[idx]


def _micro(pan):
    """{coin: {feature: markets x 14 array}}"""
    out = {}
    mids = {}
    for c, d in pan.items():
        P = d["P"]
        ya, yb = np.asarray(P["yes_ask"], float), np.asarray(P["yes_bid"], float)
        mids[c] = (ya + yb) / 2
    bt_ts, bt_cl = _spot_series("KXBTC15M")
    lbt = np.log(bt_cl)
    for c, d in pan.items():
        P = d["P"]
        g = lambda k: np.asarray(P[k], float)
        ya, yb = g("yes_ask"), g("yes_bid")
        mid = mids[c]
        spot, strike, v = g("spot"), g("strike"), g("vol1m")
        tau = (15 - E.MIN)[None, :].astype(float)
        q = ndtr(np.log(spot / strike) / (v * np.sqrt(tau)))
        sh = lambda a, k: np.concatenate([np.full((a.shape[0], k), np.nan), a[:, :-k]], 1)
        F = {}
        F["spread"] = ya - yb
        F["dspr1"] = F["spread"] - sh(F["spread"], 1)
        F["dmid1"] = mid - sh(mid, 1)
        F["dmid3"] = mid - sh(mid, 3)
        F["lag1"] = (q - sh(q, 1)) - F["dmid1"]            # fair value moved more than the Kalshi mid
        F["lag3"] = (q - sh(q, 3)) - F["dmid3"]
        st = np.zeros_like(mid)
        for j in range(1, 14):
            same = np.abs(mid[:, j] - mid[:, j - 1]) < 1e-9
            st[:, j] = np.where(same, st[:, j - 1] + 1, 0)
        F["stale"] = np.minimum(st, 6)
        vol = np.nan_to_num(g("volume"))
        F["lvol"] = np.log1p(vol)
        cv = np.cumsum(vol, 1)
        F["lvol3"] = np.log1p(cv - np.concatenate([np.zeros((len(cv), 3)), cv[:, :-3]], 1))
        F["gap1"] = np.repeat((mid[:, :1] - q[:, :1]), 14, 1)    # minute-1 open gap vs spot fair value
        F["open_mid"] = np.repeat(mid[:, :1] - 0.5, 14, 1)
        hr = ((d["open_ts"] % 86400) / 3600.0)[:, None] + E.MIN[None, :] / 60
        F["hsin"], F["hcos"] = np.sin(2 * np.pi * hr / 24), np.cos(2 * np.pi * hr / 24)
        F["ask_dip"] = ya - np.fmin(g("ask_low"), ya)          # ask traded lower inside the minute
        F["bid_pop"] = np.fmax(g("bid_high"), yb) - yb
        ref = "KXETH15M" if c == "KXBTC15M" else "KXBTC15M"
        ri = {int(o): i for i, o in enumerate(pan[ref]["open_ts"])}
        idx = np.array([ri.get(int(o), -1) for o in d["open_ts"]])
        rm = np.where(idx[:, None] >= 0, mids[ref][np.maximum(idx, 0)], np.nan)
        F["kl1"] = rm - sh(rm, 1)
        F["kl3"] = rm - sh(rm, 3)
        F["klag1"] = F["kl1"] - F["dmid1"]
        F["fav"] = np.abs(mid - 0.5)
        tsj = d["open_ts"][:, None] + 60 * E.MIN[None, :]
        k = np.clip((tsj - 60 - bt_ts[0]) // 60, 0, len(bt_ts) - 1).astype(int)   # close of bar ending at tsj
        ok = (tsj - 60 >= bt_ts[0]) & (tsj - 60 <= bt_ts[-1])
        bv = np.std(np.diff(lbt[-100000:])) or 1e-3
        for w, nm in ((60, "btc60"), (240, "btc240")):
            k0 = np.clip(k - w, 0, None)
            F[nm] = np.where(ok & (k - w >= 0), np.clip((lbt[k] - lbt[k0]) / (bv * math.sqrt(w)), -5, 5), np.nan)
        F["minute"] = np.broadcast_to(E.MIN[None, :].astype(float), mid.shape).copy()
        out[c] = F
    return out


def build():
    if RCACHE.exists():
        return pickle.load(open(RCACHE, "rb"))
    pan = pickle.load(open(CACHE, "rb"))
    R = E.rows(pan)
    M = _micro(pan)
    cols = []
    for f in MICRO:
        col = np.full(len(R["y"]), np.nan)
        for c in pan:
            mk = R["coin"] == c
            col[mk] = M[c][f][R["m"][mk], R["j"][mk] - 1]
        cols.append(col)
    R["M"] = np.column_stack(cols).astype(np.float32)
    # complete days only
    days, cnt = np.unique(R["day"], return_counts=True)
    R["full_days"] = days[cnt >= 0.9 * np.median(cnt)]
    del pan
    pickle.dump(R, open(RCACHE, "wb"))
    return R


# ----------------------------------------------------------------------------- scoring
def day_pnl(b, days, cost=0.0):
    pn = b["pnl"] - cost
    return np.array([pn[b["day"] == d].sum() for d in days])


def evaluate(b, days, cost=0.0):
    """The fixed bar. b: bets dict (E.bets format), days: unseen test days."""
    b = E._sub(b, np.isin(b["day"], days))
    dd = day_pnl(b, days, cost)
    dd1 = day_pnl(b, days, cost + 0.01)
    n = len(b["pnl"])
    h = len(days) // 2
    cum = np.cumsum(dd)
    res = {"bets": int(n), "cents_per_bet": round(100 * float((b["pnl"] - cost).mean()), 2) if n else 0.0,
           "usd_day": round(float(dd.mean()), 3), "t": round(E._t(dd), 2),
           "half1": round(float(dd[:h].sum()), 2), "half2": round(float(dd[h:].sum()), 2),
           "last10": round(float(dd[-10:].sum()), 2), "plus1c_total": round(float(dd1.sum()), 2),
           "plus1c_t": round(E._t(dd1), 2),
           "pct_days_pos": round(100 * float((dd > 0).mean()), 1),
           "max_dd": round(float((np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()), 2), "days": int(len(days))}
    res["passes"] = bool(n >= 100 and res["t"] >= 2.5 and res["half1"] > 0 and res["half2"] > 0
                         and res["last10"] >= 0 and res["plus1c_total"] > 0)
    return res


def halves_vs(b_new, b_base, days):
    """Does b_new beat b_base on the same days in both halves (total $ per half)?"""
    h = len(days) // 2
    a, z = day_pnl(E._sub(b_new, np.isin(b_new["day"], days)), days), day_pnl(E._sub(b_base, np.isin(b_base["day"], days)), days)
    return {"diff_half1": round(float(a[:h].sum() - z[:h].sum()), 2), "diff_half2": round(float(a[h:].sum() - z[h:].sum()), 2),
            "diff_t": round(E._t(a - z), 2), "beats_both_halves": bool(a[:h].sum() > z[:h].sum() and a[h:].sum() > z[h:].sum())}


def coin_select(b, days, on=E.LIVE_ON, off=E.LIVE_OFF, min_prior=7):
    """Honest live-coin selection: a coin's bets on test day i count only if its OOS record on test days < i has
    day-t >= on (hysteresis off). Needs min_prior earlier test days. -> filtered bets."""
    keep = np.zeros(len(b["pnl"]), bool)
    coins = np.unique(b["coin"])
    state = {c: False for c in coins}
    for i, d in enumerate(days):
        if i < min_prior:
            continue
        for c in coins:
            mk = b["coin"] == c
            dd = np.array([b["pnl"][mk & (b["day"] == x)].sum() for x in days[:i]])
            t = E._t(dd)
            state[c] = t >= on or (state[c] and t >= off)
            if state[c]:
                keep |= mk & (b["day"] == d)
    return E._sub(b, keep)
