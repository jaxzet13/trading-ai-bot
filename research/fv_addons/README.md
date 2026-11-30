# Fair-value rule add-ons next to the edge model (Nov 30 2026)

Question: apart from the two rules already live (fv_tau:KXZEC15M:10 and fv_jump:KXSOL15M:2), does any (coin, lab3 fair-value
variant) on the 9 coins add profit next to the live edge model on **unseen** days?

`nice -n 19 python3 research/fv_addons/test.py` (about 2 min; `PANEL_CACHE=<file.pkl>` caches the panels) writes `results.json`.

## Method
* 1 contract, taker at the ask in the first minute the rule fires, fee `edge.fee`, prices 5-95c, one bet per market.
* Edge model: live coins NEAR/SOL/XRP, thr 0.04, minutes 4-13, walk-forward predictions (`edge.walk_predict`). On those
  coins a rule bet counts only in markets where the model has **no** bet. On the other 6 coins every market counts.
* Days: the model's 62 test days (Sep 28 - Nov 30). Warm-up 14 days, so 48 out-of-sample days (Oct 12 - Nov 30).
* Grid: the 15 taker "hold" families of lab3 that can run live (no BTC/ETH reference columns): fv_ref, fv_t, fv_emp,
  fv_shape, fv_vol, fv_season, fv_tau, fv_drift, fv_dyn, fv_vreg, fv_liq, fv_lag, fv_jump, fv_session, fv_prev. There is a
  fixed random sample of 400 configs per family (seed 0, the same on every coin), plus the two live rules' configs. That
  makes **54,018 (coin, variant) pairs**. Luck benchmark sqrt(2 ln S) = **4.67**.
* Walk-forward: on test day i, rank the variants by their day-level t over test days 0..i-1 (days with no bets count as 0;
  >= 30 prior bets). Take the top-K (K = 1, 3, 5), or every variant with prior t >= 2.5. Pool the chosen variants' bets on
  day i (one bet per market) and score only day i.
* Mode A uses the accounting asked for: exclude the model's markets only. Mode B also drops the markets where the two
  live rules bet, which measures what an add-on contributes **beyond the setup that is live now**.

## Walk-forward add-on, 48 unseen days (1 contract)

| mode | procedure | bets/day | c/bet | $/day | t | 1st half $/d | 2nd half $/d | last 10 days $ | max DD $ |
|---|---|---|---|---|---|---|---|---|---|
| A (next to model) | top1 | 6.9 | +8.92 | +0.62 | 3.00 | +0.87 | +0.36 | +9.36 | 5.29 |
| A | top3 | 16.7 | +3.57 | +0.60 | 1.87 | +1.12 | +0.08 | +4.45 | 6.31 |
| A | top5 | 22.0 | +3.62 | +0.80 | 2.20 | +1.18 | +0.41 | +7.55 | 6.29 |
| A | t>=2.5 | 203 | -0.79 | -1.61 | -1.45 | -0.53 | -2.68 | -24.07 | 85.23 |
| B (next to model + live rules) | top1 | 3.9 | -2.51 | -0.10 | -0.74 | -0.18 | -0.01 | +0.22 | 9.31 |
| B | top3 | 17.1 | -0.51 | -0.09 | -0.36 | -0.10 | -0.08 | +2.95 | 15.12 |
| B | top5 | 26.4 | -1.47 | -0.39 | -1.18 | -0.19 | -0.59 | +2.62 | 26.01 |
| B | t>=2.5 | 166 | -0.73 | -1.21 | -1.11 | -0.20 | -2.22 | -6.02 | 78.50 |

In mode A the walk-forward picks are almost all ZEC clones of the live fv_tau rule. Its most-picked variants are fv_tau ZEC
g5773 (= the live rule) and fv_lag ZEC. Both bet in the same ZEC markets.

## The two live rules (mode A accounting)

| rule | days | bets | c/bet | $/day | t | halves $/d | last 10 days $ | max DD $ |
|---|---|---|---|---|---|---|---|---|
| fv_tau:KXZEC15M:10 | all 62 | 701 | +10.53 | +1.19 | 6.09 | +1.62 / +0.76 | +10.67 | 2.43 |
| fv_tau:KXZEC15M:10 | 48 OOS | 519 | +9.00 | +0.97 | 4.29 | +1.23 / +0.72 | +10.67 | 2.43 |
| fv_jump:KXSOL15M:2 | all 62 | 238 | +8.30 | +0.32 | 3.26 | +0.27 / +0.36 | +3.91 | 1.97 |
| fv_jump:KXSOL15M:2 | 48 OOS | 183 | +9.55 | +0.36 | 3.33 | +0.47 / +0.26 | +3.91 | 1.43 |

These rules were chosen in the Nov 12-20 forward lab, inside this window. Their numbers are not fully out of sample. The
walk-forward procedure here did pick fv_tau ZEC on 39/48 days (top5) from earlier days alone.

## Single variants that pass every test
The tests: chosen by top5 or t>=2.5 on more than half the OOS days, OOS t >= 2.5 on the days chosen, both halves > 0, last
10 days >= 0, and >= 100 bets.

* Mode A: 773 variants pass, **all on ZEC**. Between 40% and 99% of their bets fall in the same markets as the live
  fv_tau:KXZEC15M:10. They re-discover the ZEC effect that already trades live; none of them is a new add-on. The best by
  t is fv_dyn:KXZEC15M:g19474: +9.2c, t 5.1, with 89% of its bets in fv_tau's markets.
* No variant on any other coin passes. The best per coin all have t < 2: SOL fv_jump t 1.95 (the live rule's family),
  DOGE fv_prev t 1.56, XRP fv_vreg t 1.20, others below 1.
* Mode B (beyond the live set): **none pass**. Every walk-forward procedure loses money.

**Conclusion: no new (coin, fv variant) add-on is supported. The only real effect is the ZEC fair-value gap, and
fv_tau:KXZEC15M:10 already trades it. fv_jump:KXSOL15M:2 holds up under the same accounting.**
