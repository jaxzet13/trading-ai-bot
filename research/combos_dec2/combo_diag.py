"""Diagnostic only: can multi-leg combos be priced from local data? Realized P(all legs win) vs the product of the legs'
asks, for the leg sets quoted in research/crypto_combos/quotes.jsonl (8 RFQ quotes, all from ONE moment on Nov 28).
Break-even markup = realized joint / product of asks; the quotes show the markup market makers actually charge.
    python3 research/combos_dec2/combo_diag.py  -> combo_diag.json
"""
import json
from pathlib import Path
import numpy as np

OUT = Path(__file__).resolve().parent
Z = np.load(OUT / "aligned.npz")
coins = [str(c) for c in Z["coins"]]
ya, yb, res = Z["yes_ask"], Z["yes_bid"], Z["result"].astype(float)
q = [json.loads(l) for l in open(OUT.parent / "crypto_combos/quotes.jsonl")]
out = {"quotes": [{"k": d["k"], "side": d["side"], "product_of_asks": d["product_of_asks"],
                   "quote": d["quote_price_to_buy"], "quote_over_product": d["quote_over_product"]} for d in q]}
sets = {2: [0, 1], 3: [0, 1, 2], 5: [0, 1, 2, 3, 4], 9: list(range(9))}   # BTC ETH SOL XRP HYPE ... as in the quotes
rows = []
for k, legs in sets.items():
    for side in ("yes", "no"):
        for m in (3, 7, 11):
            j = m - 1
            a = ya[:, legs, j] if side == "yes" else 1 - yb[:, legs, j]
            win = res[:, legs] if side == "yes" else 1 - res[:, legs]
            ok = np.isfinite(a).all(1) & (a >= 0.05).all(1) & (a <= 0.95).all(1)
            prod = np.prod(a, 1)
            allw = win.all(1)
            for lo, hi in ((0.0, 0.05), (0.05, 0.2), (0.2, 0.4), (0.4, 0.7), (0.7, 1.0)):
                s = ok & (prod >= lo) & (prod < hi)
                if s.sum() < 50:
                    continue
                rows.append({"k": k, "side": side, "minute": m, "product_bucket": [lo, hi], "n": int(s.sum()),
                             "mean_product": round(float(prod[s].mean()), 4), "realized_joint": round(float(allw[s].mean()), 4),
                             "break_even_markup": round(float(allw[s].mean() / prod[s].mean()), 2),
                             "same_side_all_coins_agree_note": "legs bought at their own asks"})
out["empirical"] = rows
json.dump(out, open(OUT / "combo_diag.json", "w"), indent=1)
for r in rows:
    print(r["k"], r["side"], r["minute"], r["product_bucket"], r["n"], r["mean_product"], r["realized_joint"], r["break_even_markup"])
