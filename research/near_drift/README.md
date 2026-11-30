# The old NEAR drift rule, retested for a comeback (Nov 30 2026)

Account holder: "Try continuing the near rule but change it a bit so it's a better version maybe bc that carried us".
`python3 research/near_drift/test.py` -> results.json. Same accounting as research/fv_addons: 1 contract, taker, fee,
one bet per market, NEAR bets only count where the live edge model has none, 48 unseen days (Oct 12 - Nov 30).
Variants fixed before looking.

| version | bets | per bet | $/day | t | halves $/day | last 10 days | max drawdown | wins >= 70c/contract |
|---|---|---|---|---|---|---|---|---|
| original fv_drift:KXNEAR15M:14 | 1185 | -0.90c | -0.22 | -0.56 | -0.02 / -0.43 | -$10.85 | $14.86 | 125 |
| long shots only (first signal <= 25c) | 468 | +1.55c | +0.15 | +0.93 | +0.22 / +0.09 | -$2.46 | $5.75 | 93 |
| only when the model does not disagree | 1138 | -0.76c | -0.18 | -0.47 | -0.04 / -0.32 | -$9.46 | $13.41 | 122 |
| long shots + model not against | 451 | +1.59c | +0.15 | +0.97 | +0.19 / +0.11 | -$1.65 | $4.94 | 90 |
| stricter gap (14c -> 18c) | 558 | -1.12c | -0.13 | -0.51 | +0.09 / -0.35 | -$8.81 | $10.75 | 68 |
| long shots as a band inside the rule (live form) | 721 | -0.22c | -0.03 | -0.17 | -0.03 / -0.04 | -$2.59 | $5.89 | 133 |
| walk-forward best of 600 drift variants | 1508 | +0.09c | +0.03 | +0.08 | -0.12 / +0.18 | +$2.02 | $15.46 | - |

Verdict: no version has an edge. The best (+1.6c, t ~1) is inside the noise, loses over the last 10 days, and turns
negative when written the way the live bot would run it. Not deployed.
