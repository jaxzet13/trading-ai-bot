"""Dec 2 full check (account holder: "Havnt seen a single win ... full test and check on the strategies").
1) Every real bet since the Dec 1 16:55 restart, broken down by rule / coin / side / price.
2) Parity: the walk-forward backtest (corrected data) on the SAME markets the live bot bet - did the backtest also
   lose there (market/variance) or only live (a live bug)?  Writes results.json."""
import collections, json, sys, time
sys.path.insert(0, ".")
import numpy as np
from kalshi15m import edge as E
from kalshi15m.fwdscore import fetch_markets

SINCE = 1796144100          # Dec 1 16:55 UTC restart
ev = [json.loads(l) for l in open(E.REAL_LOG) if l.strip()]
st = {e["ticker"]: e for e in ev if e.get("event") == "settle"}
bets = [e for e in ev if e.get("event") == "order_intent" and e["ts"] >= SINCE and e["ticker"] in st]
rows = []
for o in bets:
    s = st[o["ticker"]]
    rows.append(dict(rule=o["rule"].split(":")[0], coin=o["series"][2:-3], side=o["side"], price=o["price"], minute=o["minute"],
                     win=s["result"] == o["side"], pnl=s["pnl"], ots=o["close_ts"] - 900, series=o["series"], ts=o["ts"]))
def agg(key):
    g = collections.defaultdict(list)
    for r in rows: g[key(r)].append(r)
    return {str(k): dict(bets=len(v), won=sum(r["win"] for r in v), implied=round(sum(r["price"] for r in v), 1),
                          pnl=round(sum(r["pnl"] for r in v), 2)) for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}
out = {"n": len(rows), "won": sum(r["win"] for r in rows), "implied_wins": round(sum(r["price"] for r in rows), 1),
       "pnl": round(sum(r["pnl"] for r in rows), 2), "by_rule": agg(lambda r: r["rule"]), "by_coin": agg(lambda r: r["coin"]),
       "by_side": agg(lambda r: r["side"]), "by_price": agg(lambda r: "<0.35" if r["price"] < .35 else ("0.35-0.55" if r["price"] < .55 else ">=0.55"))}
print(json.dumps({k: v for k, v in out.items() if k != "by_price"}, indent=1)); print(out["by_price"])

coins = sorted({r["series"] for r in rows if r["rule"] == "edge"})
for c in coins:
    try: fetch_markets(c, lambda *a: None)
    except Exception as e: print(c, "refresh failed", e)
    time.sleep(2)
R = E.rows(E.load_panels(coins=sorted(set(coins) | {"KXBTC15M", "KXETH15M"}), log=lambda *a: None))
p, _ = E.walk_predict(R, lambda *a: None)
b = E.bets(R, p, E.THR)
m = np.isin(b["coin"], coins) & (b["ots"] >= SINCE - 900)
bt = {(str(b["coin"][i]), int(b["ots"][i])): (int(b["side"][i]), float(b["price"][i]), float(b["pnl"][i]), bool(b["win"][i])) for i in np.nonzero(m)[0]}
live = {(r["series"], r["ots"]): r for r in rows if r["rule"] == "edge"}
shared = [k for k in live if k in bt]
same_side = sum((bt[k][0] == 1) == (live[k]["side"] == "yes") for k in shared)
par = {"backtest_bets_same_period": len(bt), "backtest_pnl_1c": round(sum(v[2] for v in bt.values()), 2),
       "backtest_win": sum(v[3] for v in bt.values()), "backtest_implied": round(sum(v[1] for v in bt.values()), 1),
       "live_model_bets": len(live), "shared": len(shared), "shared_same_side": same_side,
       "live_only": len([k for k in live if k not in bt]),
       "shared_backtest_pnl_1c": round(sum(bt[k][2] for k in shared), 2),
       "backtest_by_side": {s: dict(n=sum(1 for v in bt.values() if v[0] == sv), won=sum(v[3] for v in bt.values() if v[0] == sv))
                            for s, sv in (("yes", 1), ("no", -1))}}
print("PARITY", json.dumps(par, indent=1))
out["parity"] = par
json.dump(out, open("research/live_check_dec2/results.json", "w"), indent=1)
