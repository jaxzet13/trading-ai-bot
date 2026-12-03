"""Paper-shadow of the paused edge model: every console line "edge model: ... (coin not live)" is what the model
would have done live. One bet per market (first line with net edge >= the entry bar), bought at the ask
(YES at ask, NO at 1 - bid), 1 contract, settled from the downloaded market results. Usage:
python3 research/shadow/shadow.py [thr]"""
import re, sys, json, glob
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from kalshi15m.edge import fee

ROOT = Path(__file__).resolve().parents[2]
thr = float(sys.argv[1]) if len(sys.argv) > 1 else 0.04
_m = json.load(open(ROOT / "kalshi15m/edge_model.json"))
START, END = _m["start"], _m["end"]   # the live model only bets in these minutes
L = open(ROOT / "data/kalshi15m/real_top5_live_console.log").read().splitlines()
head = re.compile(r"^\d\d:\d\d:\d\d (KX\w+15M-\w+-\d+) m(\d+) .*bid/ask=([\d.]+)/([\d.]+)")
edg = re.compile(r"net edge YES ([+-][\d.]+)c / NO ([+-][\d.]+)c \(coin not live\)")
res = {}
for f in glob.glob(str(ROOT / "data/kalshi15m/fwd/*_markets.csv")):
    m = pd.read_csv(f)
    res.update(dict(zip(m.ticker, m.result)))
bets, cur = {}, None
for ln in L:
    h = head.match(ln)
    if h:
        cur = h.groups(); continue
    e = edg.search(ln)
    if e and cur and cur[0] not in bets:
        ey, en = float(e.group(1)) / 100, float(e.group(2)) / 100
        tk, mn, bid, ask = cur[0], int(cur[1]), float(cur[2]), float(cur[3])
        if not START <= mn <= END:
            continue
        if ey >= thr and ey >= en:
            bets[tk] = ("yes", ask, ey, mn)
        elif en >= thr:
            bets[tk] = ("no", 1 - bid, en, mn)
rows = []
for tk, (side, px, ed, mn) in bets.items():
    r = res.get(tk)
    if r is None or pd.isna(r):
        continue
    win = (r == 1) == (side == "yes")
    rows.append({"ticker": tk, "coin": tk.split("-")[0], "side": side, "price": px, "edge": ed, "win": int(win),
                 "pnl": (1 - px if win else -px) - fee(px)})
d = pd.DataFrame(rows)
out = {"thr": thr, "signals": len(bets), "settled": len(d)}
if len(d):
    out["all"] = {"bets": len(d), "wins": int(d.win.sum()), "implied_wins": round(float(d.price.sum()), 1),
                  "cents_per_bet": round(100 * d.pnl.mean(), 2), "pnl_1c": round(float(d.pnl.sum()), 2)}
    out["per_coin"] = {c: {"bets": len(g), "wins": int(g.win.sum()), "implied": round(float(g.price.sum()), 1),
                           "cents_per_bet": round(100 * g.pnl.mean(), 2)} for c, g in d.groupby("coin")}
    out["first"], out["last"] = d.ticker.min(), d.ticker.max()
print(json.dumps(out, indent=1))
(ROOT / "research/shadow/shadow.json").write_text(json.dumps(out, indent=1))
