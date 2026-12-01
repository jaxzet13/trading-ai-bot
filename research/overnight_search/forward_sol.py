"""Forward (paper) test of the one overnight-search survivor (Dec 1 2026), no money:
SOL YES, minutes 7-9, yes ask 85-95c, only if the SOL market mid moved less than 2c over the last 3 minutes
(dmid3 in [-0.02, 0.02)). First qualifying minute per market, taker at that minute's ask, Kalshi fee.
Frozen Dec 1 03:50 UTC; forward days = days after 2026-11-30. Promote at small size only at >= 60 forward bets,
>= +3c a bet, both halves positive.   python3 research/overnight_search/forward_sol.py
"""
import json, sys, time
import numpy as np
sys.path.insert(0, ".")
from kalshi15m import edge as E, lab3
FREEZE_DAY = int(time.mktime(time.strptime("2026-12-01", "%Y-%m-%d")) // 86400)
pan = E.load_panels(log=lambda *a: None)
d = pan["KXSOL15M"]; P = d["P"]
ya, yb = np.asarray(P["yes_ask"], float), np.asarray(P["yes_bid"], float)
mid = (ya + yb) / 2
dm3 = np.full_like(mid, np.nan); dm3[:, 3:] = mid[:, 3:] - mid[:, :-3]
cols = np.nonzero((lab3.MIN >= 7) & (lab3.MIN <= 9))[0]
ok = np.zeros_like(mid, bool)
ok[:, cols] = (dm3[:, cols] >= -0.02) & (dm3[:, cols] < 0.02) & (ya[:, cols] >= 0.85) & (ya[:, cols] < 0.96)
has = ok.any(1); first = ok.argmax(1)
res = np.asarray(d["result"], float)
idx = np.nonzero(has & np.isfinite(res))[0]
px = ya[idx, first[idx]]
pnl = (res[idx] == 1) - px - E.fee(px)
day = (np.asarray(d["open_ts"])[idx] // 86400)
def card(m):
    p = pnl[m]; n = len(p)
    if not n: return {"bets": 0}
    h = n // 2
    return {"bets": n, "cents_per_bet": round(100 * p.mean(), 2), "pnl": round(p.sum(), 2),
            "halves": [round(p[:h].sum(), 2), round(p[h:].sum(), 2)], "days": int(len(np.unique(day[m])))}
out = {"updated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()),
       "backtest_oct12_nov30": card((day >= FREEZE_DAY - 50) & (day < FREEZE_DAY)),
       "forward": card(day >= FREEZE_DAY)}
f = out["forward"]
out["promote"] = bool(f.get("bets", 0) >= 60 and f["cents_per_bet"] >= 3 and min(f["halves"]) > 0)
json.dump(out, open("research/overnight_search/forward_sol.json", "w"), indent=1)
print(json.dumps(out))
