"""Can the 15-minute crypto edge model make money in Kalshi COMBOS? (Nov 29 2026, separate research, no live changes)

Account holder: "Start backtesting our already profitable 15m crypto but with combos on kalshi".

A combo pays $1 per contract only if EVERY leg wins. Kalshi combos have no price history: a combo market exists only once somebody
asks for a quote (RFQ) and market makers answer. So the price is unknown here and is tested as a range:
  fair   = product of the legs' prices at the time the model bets (what the same bets cost one by one)
  priced = fair x (1 + margin) for margin 0%, 10%, 25%, 50%, plus Kalshi's taker fee on the combo price
Legs: the live edge model's own out-of-sample bets (same walk-forward, same entry bar and minutes), one bet per coin per
15-minute window. Combos are built per window from the bets that fire in it (the k most confident), k = 2, 3, 4, 5.
Return per $ staked = win / (price + fee) - 1; days are the unit for t. Singles are shown for comparison.

Also measured: do the coins' results move together? (realized P(all legs win) against the product of the legs' prices.)

    python3 research/crypto_combos/backtest.py   -> research/crypto_combos/results.json
"""
import itertools
import json
import math
import sys
import time

import numpy as np

sys.path.insert(0, ".")
from kalshi15m import edge as E                        # noqa: E402

OUT = "research/crypto_combos/results.json"
MARGINS = (0.0, 0.10, 0.25, 0.50)
THRS = (0.04, 0.06, 0.08)
KS = (2, 3, 4, 5)


def fee(p):
    return 0.07 * p * (1 - p)


def tstat(v):
    v = np.asarray(v, float)
    s = v.std(ddof=1) if len(v) > 2 else 0.0
    return float(v.mean() / s * math.sqrt(len(v))) if s > 0 else 0.0


def main():
    R = E.rows(E.load_panels(log=lambda *a: None))
    p, days = E.walk_predict(R)
    live = set(json.load(open(E.MODEL)).get("live_coins", []))
    res = {"updated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "days": len(days), "live_coins": sorted(live)}

    # ---- do the coins move together? realized outcomes of the same 15-minute window
    first = {}
    for c, o, y in zip(R["coin"], R["ots"], R["y"]):
        first[(c, int(o))] = y
    coins = sorted(set(R["coin"]))
    win_ots = sorted({o for (_, o) in first})
    full = [o for o in win_ots if all((c, o) in first for c in coins)]
    Y = np.array([[first[(c, o)] for c in coins] for o in full])        # windows x coins, 1 = YES
    marg = Y.mean(0)
    corr = {}
    for k in (2, 3, 5, 9):
        sub = list(itertools.combinations(range(len(coins)), k)) if k < 9 else [tuple(range(9))]
        up = np.mean([Y[:, list(s)].all(1).mean() / max(np.prod(marg[list(s)]), 1e-9) for s in sub])
        dn = np.mean([(1 - Y[:, list(s)]).all(1).mean() / max(np.prod(1 - marg[list(s)]), 1e-9) for s in sub])
        corr[str(k)] = {"all_up_vs_independent": round(float(up), 2), "all_down_vs_independent": round(float(dn), 2)}
    res["move_together"] = {"windows": len(full), "yes_rate": {c: round(float(m), 3) for c, m in zip(coins, marg)}, "by_legs": corr,
                            "note": "1.0 = independent; above 1 means 'all legs win together' is more likely than the product of the marginals"}

    # ---- the model's bets, combos built per window
    res["combos"] = {}
    for thr in THRS:
        b = E.bets(R, p, thr)
        keep = np.isin(b["coin"], list(live)) & np.isin(b["day"], days)
        b = E._sub(b, keep)
        order = np.argsort(b["ots"], kind="stable")
        b = E._sub(b, order)
        by_win = {}
        for i, o in enumerate(b["ots"]):
            by_win.setdefault(int(o), []).append(i)
        single = {d: float(b["pnl"][b["day"] == d].sum()) for d in days}
        r = {"singles": {"bets": int(len(b["pnl"])), "usd_per_day": round(float(np.mean(list(single.values()))), 3),
                         "cents_per_bet": round(100 * float(b["pnl"].mean()), 2), "t": round(tstat(list(single.values())), 2)}}
        for k in KS:
            legs_by_day = {}
            rec = []
            for o, idx in by_win.items():
                if len(idx) < k:
                    continue
                top = sorted(idx, key=lambda i: -b["edge"][i])[:k]
                fair = float(np.prod(b["price"][top]))
                win = float(np.all(b["win"][top] == 1))
                q_all = float(np.prod(b["q"][top]))
                rec.append((int(b["day"][top[0]]), fair, win, q_all, float(b["pnl"][top].sum())))
            if len(rec) < 10:
                r[f"k{k}"] = {"combos": len(rec), "note": "too few windows with this many bets"}
                continue
            dd = np.array([x[0] for x in rec]); fair = np.array([x[1] for x in rec]); win = np.array([x[2] for x in rec])
            q_all = np.array([x[3] for x in rec]); sing = np.array([x[4] for x in rec])
            blk = {"combos": len(rec), "per_day": round(len(rec) / len(days), 2), "hit_rate": round(float(win.mean()), 4),
                   "model_hit_rate_if_independent": round(float(q_all.mean()), 4),
                   "price_product_avg": round(float(fair.mean()), 4), "same_legs_as_singles_cents_per_$": round(100 * float(sing.sum() / fair.sum()), 2)}
            for m in MARGINS:
                price = fair * (1 + m)
                cost = price + fee(np.minimum(price, 0.99))
                pnl = win - cost
                per_day = np.array([pnl[dd == d].sum() for d in days])
                stake_day = np.array([cost[dd == d].sum() for d in days])
                h = len(days) // 2
                longest, cur = 0, 0
                for w in win:
                    cur = 0 if w else cur + 1
                    longest = max(longest, cur)
                blk[f"margin_{int(m * 100)}"] = {
                    "return_per_dollar_pct": round(100 * float(pnl.sum() / cost.sum()), 1),
                    "usd_per_day_at_1_dollar_a_combo": round(float(per_day.mean()), 3), "t": round(tstat(per_day), 2),
                    "halves_usd_per_day": [round(float(per_day[:h].mean()), 3), round(float(per_day[h:].mean()), 3)],
                    "days_up": int((per_day > 0).sum()), "worst_day": round(float(per_day.min()), 2), "longest_losing_streak": longest}
            r[f"k{k}"] = blk
        res["combos"][f"thr_{thr}"] = r
        print(f"thr {thr}:", json.dumps({k: (v if k == 'singles' else {kk: (vv if not kk.startswith('margin') else vv['return_per_dollar_pct']) for kk, vv in v.items() if kk in ('combos', 'hit_rate', 'model_hit_rate_if_independent', 'margin_0', 'margin_25')}) for k, v in r.items()}))
    json.dump(res, open(OUT, "w"), indent=1)
    print("move_together", json.dumps(res["move_together"]))


if __name__ == "__main__":
    main()
