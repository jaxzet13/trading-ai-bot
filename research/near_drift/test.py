"""Can the old NEAR drift rule (fv_drift:KXNEAR15M:14, the source of most $3-4 wins Nov 13-23) come back in a better form?

Nov 30 2026, account holder: "Try continuing the near rule but change it a bit so it's a better version".
Same accounting as research/fv_addons: 1 contract, taker at the ask, fee, prices 5-95c, one bet per market, and on NEAR a
rule bet only counts where the live edge model (N/S/X, thr 0.04) has NO bet. Scored on the model's test days after a 14-day
warm-up (unseen days). Variants were fixed BEFORE looking at results:
  V0 original rule                     V1 long shots only (price <= 25c, where the $3-4 wins came from)
  V2 only when the model does not disagree (model edge on the same side >= 0 at that minute)
  V3 V1 and V2                          V4 stricter gap (edge 0.18 instead of 0.14)
  WF walk-forward: each day use the fv_drift NEAR grid variant with the best t on EARLIER days only (>= 30 prior bets)
    python3 research/near_drift/test.py   -> research/near_drift/results.json
"""
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, "."); sys.path.insert(0, "research/fv_addons")
from kalshi15m import edge as E, lab3
import test as FA

COIN = "KXNEAR15M"
ORIG = {"start": 4, "end": 10, "edge": 0.14, "band": "05-95", "L": 1, "a": -0.25, "vm": 1.0}
pan = E.load_panels(log=lambda *a: None)
R = E.rows(pan); p, tdays = E.walk_predict(R, log=lambda *a: None)
side, _, _, _ = E.pick(p, R["ya"], R["yb"], E.THR)
hit = (side != 0) & (R["j"] >= E.START) & (R["j"] <= E.END) & np.isfinite(p) & np.isin(R["coin"], FA.LIVE_MODEL)
nm = R["coin"] == COIN
model_m = set(np.unique(R["m"][hit & nm]).tolist())
pq = {(int(m), int(j)): float(q) for m, j, q in zip(R["m"][nm], R["j"][nm], p[nm])}   # model P(yes) per (market, minute)
d = pan[COIN]; ctx = lab3.Ctx(COIN, FA._Pan(d))
tpos = {int(x): i for i, x in enumerate(tdays)}
dayidx = np.array([tpos.get(int(x), -1) for x in d["open_ts"] // 86400])
excl = np.zeros(len(dayidx), bool); excl[list(model_m)] = True
ND, W = len(tdays), FA.WARM

def bets(cfg):
    y, n, _ = lab3.FAMILIES["fv_drift"]["fn"](ctx, cfg)
    sd, minute = lab3.first(y, n)
    idx = np.nonzero((sd != 0) & ~excl & (dayidx >= 0))[0]
    j = minute[idx] - 1; yes = sd[idx] == 1
    price = np.where(yes, ctx.P["yes_ask"][idx, j], ctx.P["no_ask"][idx, j])
    ok = np.isfinite(price) & (price >= E.PMIN) & (price <= E.PMAX)
    idx, j, yes, price = idx[ok], j[ok], yes[ok], price[ok]
    win = ((ctx.result[idx] == 1) == yes).astype(float)
    q = np.array([pq.get((int(m), int(jj)), np.nan) for m, jj in zip(idx, j)])   # decision minute = j (fill at j+1 quote)
    medge = np.where(yes, q - price, (1 - q) - price)
    return dict(m=idx, price=price, pnl=win - price - E.fee(price), day=dayidx[idx], medge=medge)

def card(b, mask):
    dd = np.zeros(ND); nb = np.zeros(ND)
    np.add.at(dd, b["day"][mask], b["pnl"][mask]); np.add.at(nb, b["day"][mask], 1)
    s = FA.stats(dd[W:], nb[W:]); s["big_wins_ge_70c_per_contract"] = int((b["pnl"][mask & (b["day"] >= W)] >= 0.7).sum()); return s

out = {"oos_days": ND - W}
b0 = bets(ORIG)
out["V0_original"] = card(b0, np.ones(len(b0["m"]), bool))
out["V1_longshots_le25c"] = card(b0, b0["price"] <= 0.25)
out["V2_model_not_against"] = card(b0, ~(b0["medge"] < 0))
out["V3_longshot_and_model_ok"] = card(b0, (b0["price"] <= 0.25) & ~(b0["medge"] < 0))
b4 = bets({**ORIG, "edge": 0.18})
out["V4_edge_0.18"] = card(b4, np.ones(len(b4["m"]), bool))
# walk-forward over the fv_drift grid on NEAR
grid = lab3.grid_list(lab3.FAMILIES["fv_drift"]["grid"])
rng = np.random.default_rng(1); pick = np.sort(rng.choice(len(grid), min(600, len(grid)), replace=False))
D = np.zeros((len(pick), ND)); Nn = np.zeros((len(pick), ND))
for i, g in enumerate(pick):
    b = bets(grid[g]); np.add.at(D[i], b["day"], b["pnl"]); np.add.at(Nn[i], b["day"], 1)
wf_d, wf_n, chosen = np.zeros(ND), np.zeros(ND), []
for t in range(W, ND):
    cs = Nn[:, :t].sum(1); mu = D[:, :t].mean(1); sd = D[:, :t].std(1, ddof=1)
    tt = np.where((cs >= 30) & (sd > 0), mu / np.where(sd > 0, sd, 1) * np.sqrt(t), -np.inf)
    k = int(np.argmax(tt)); chosen.append(int(pick[k])); wf_d[t], wf_n[t] = D[k, t], Nn[k, t]
out["WF_best_prior_variant"] = FA.stats(wf_d[W:], wf_n[W:]); out["WF_most_chosen"] = str(grid[max(set(chosen), key=chosen.count)])
out["grid_variants"] = int(len(pick))
json.dump(out, open("research/near_drift/results.json", "w"), indent=1)
for k, v in out.items():
    if isinstance(v, dict): print(f"{k:28s} bets {v['bets']:4d} {v['cents_per_bet']:+6.2f}c ${v['usd_per_day']:+.3f}/d t {v['t']:+.2f} halves {v['first_half_usd_day']:+.3f}/{v['second_half_usd_day']:+.3f} last10 {v['last10_usd']:+.2f} maxDD {v['max_drawdown']} big {v.get('big_wins_ge_70c_per_contract','')}")
    else: print(k, v)

# exact live form: band 05-25 inside the rule (the rule may fire at a later minute once the price is <= 25c)
b5 = bets({**ORIG, "band": "05-25"})
out["V1b_band_05_25_live_form"] = card(b5, np.ones(len(b5["m"]), bool))
json.dump(out, open("research/near_drift/results.json", "w"), indent=1)
v = out["V1b_band_05_25_live_form"]
print(f"V1b live form bets {v['bets']} {v['cents_per_bet']:+.2f}c ${v['usd_per_day']:+.3f}/d t {v['t']} halves {v['first_half_usd_day']}/{v['second_half_usd_day']} last10 {v['last10_usd']} maxDD {v['max_drawdown']} big {v['big_wins_ge_70c_per_contract']}")
