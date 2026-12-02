"""Build aligned cross-coin arrays (windows x 9 coins x 14 minutes) from the cached panel. Local data only.
    nice -n 19 python3 research/combos_dec2/build.py  -> research/combos_dec2/aligned.npz (not committed; regenerable)
"""
import pickle, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
COINS = ["KXBTC15M", "KXETH15M", "KXSOL15M", "KXXRP15M", "KXHYPE15M", "KXBNB15M", "KXNEAR15M", "KXDOGE15M", "KXZEC15M"]
COLS = ["yes_ask", "yes_bid", "spot", "strike", "vol1m", "r1", "r3", "ret_from_open", "prev_ret"]

pan = pickle.load(open(ROOT / "data/research_cache/panels_dec2.pkl", "rb"))
ots = sorted(set.intersection(*[set(pan[c]["open_ts"].tolist()) for c in COINS]))
ots = np.array(ots, np.int64)
W = len(ots)
A = {k: np.full((W, 9, 14), np.nan, np.float32) for k in COLS}
res = np.full((W, 9), -1, np.int8)
for ci, c in enumerate(COINS):
    d = pan[c]
    pos = {int(o): i for i, o in enumerate(d["open_ts"])}
    idx = np.array([pos[int(o)] for o in ots])
    res[:, ci] = np.asarray(d["result"])[idx]
    for k in COLS:
        A[k][:, ci, :] = np.asarray(d["P"][k], float)[idx]
np.savez_compressed(OUT / "aligned.npz", ots=ots, result=res, coins=np.array(COINS), **A)
print(W, "windows", (res < 0).sum(), "missing results")
