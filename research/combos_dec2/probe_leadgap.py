"""Robustness probe of the leadgap / NO / 30-50c family found by search.py (diagnostics; not a selection step).
Variants: signal at the SAME minute as entry (as searched) vs signal from the PREVIOUS minute (guards against a spot/quote
timestamp skew), per coin, per minute, per cut; full period and OOS (days >= 14)."""
import sys, math
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import search as S

lg = S.SIGS["leadgap"][0]
lg_prev = np.full_like(lg, np.nan); lg_prev[:, :, 1:] = lg[:, :, :-1]
B = S.BANDS.index((30, 50)); W = S.WINS.index((4, 13))

def run(sig, cut, b=B, w=W, kind="pN"):
    side = S.side_of(sig, cut, kind)
    pn, j = S.leg_bets(side, b, w)
    gp, gn = S.to_groups(pn)
    return gp, gn, pn, j

def line(tag, dd, nb):
    st = S.stats(dd, nb); st1 = S.stats(dd, nb, 0.01)
    print(f"{tag:42s} bets {st['bets']:5d} {st['cents_per_bet']:+6.2f}c t {st['t']:5.2f} halves {st['first_half_usd_day']:+.3f}/{st['second_half_usd_day']:+.3f} "
          f"last10 {st['last10_usd']:+6.2f} %d+ {st['pct_days_positive_of_active']} DD {st['max_drawdown']} 1c {st1['cents_per_bet']:+.2f}c t {st1['t']}")

for cut in (0.5, 1.0, 1.5):
    for nm, sig in (("same-minute", lg), ("prev-minute", lg_prev)):
        gp, gn, pn, j = run(sig, cut)
        g = S.GROUPS.index("ALTS")
        line(f"ALTS cut {cut} {nm} FULL", gp[g], gn[g])
        line(f"ALTS cut {cut} {nm} OOS", gp[g, S.WARM:], gn[g, S.WARM:])
gp, gn, pn, j = run(lg, 0.5)
for c in range(9):
    line(f"  {S.GROUPS[c]} cut0.5 same FULL", gp[c], gn[c])
gp, gn, pn, j = run(lg_prev, 0.5)
for c in range(9):
    line(f"  {S.GROUPS[c]} cut0.5 prev FULL", gp[c], gn[c])
# other bands/kinds for context (ALTS, cut 0.5, minutes 4-13, prev-minute signal)
for b in range(len(S.BANDS)):
    for kind in ("pY", "pN", "nY", "nN"):
        gp, gn, _, _ = run(lg_prev, 0.5, b=b, kind=kind)
        g = S.GROUPS.index("ALTS")
        line(f"ctx ALTS prev {kind} band {S.BANDS[b]}", gp[g], gn[g])
