"""Top up one coin's 15m public data (default SOL) (settled markets, candles, spot) from the last saved market to now, so
forward_sol.py is scored on current days. Downloads only: no model refit, no orders. Used while STOP_EDGE pauses
the edge loop, which normally does this.   python3 research/overnight_search/refresh_sol.py [SERIES]"""
import math, sys, time
import pandas as pd
sys.path.insert(0, ".")
from kalshi15m import data as D
import requests
from kalshi15m import fwdscore
from kalshi15m.fwdscore import FWD_DIR, fetch_spot
_get0 = fwdscore._get
def _get_retry(url, params, tries=30):            # Coinbase returns a one-off 5xx now and then on a long trade crawl
    for a in range(8):
        try:
            return _get0(url, params, tries)
        except requests.HTTPError as e:
            if a == 7 or e.response is None or e.response.status_code < 500:
                raise
            time.sleep(min(60, 2 ** a))
fwdscore._get = _get_retry
S = sys.argv[1] if len(sys.argv) > 1 else "KXSOL15M"
mp, cp = FWD_DIR / f"{S}_markets.csv", FWD_DIR / f"{S}_candles.csv"
old_m, old_c = pd.read_csv(mp), pd.read_csv(cp)
last = int(old_m.open_ts.max())
mk = D.fetch_markets(S, max(1, math.ceil((time.time() - last) / 86400) + 1))
new = mk[(mk.open_ts > last) & ~mk.ticker.isin(set(old_c.ticker))].sort_values("open_ts")
print("new markets", len(new), flush=True)
for i in range(0, len(new), 200):                 # save as we go; stop at the first refusal
    part = new.iloc[i:i + 200]
    cd = D.fetch_candles(S, part)
    old_c = pd.concat([old_c, cd], ignore_index=True).drop_duplicates(["ticker", "ts"])
    old_m = pd.concat([old_m, part], ignore_index=True).drop_duplicates("ticker").sort_values("open_ts")
    old_c.to_csv(cp, index=False)
    old_m.to_csv(mp, index=False)
    print("saved", i + len(part), flush=True)
    time.sleep(5)
fetch_spot(S)
