# Cross-market / basket / combo search, Dec 2 2026: nothing passes the placebo bar. Nothing to deploy

Research only. Local data only (`data/research_cache/panels_dec2.pkl`); no Kalshi API calls. Nothing here is read by the live bot.

    nice -n 19 python3 research/combos_dec2/build.py         # aligned.npz (5,755 windows x 9 coins x 14 minutes; regenerable, ~14 MB, do not commit)
    nice -n 19 python3 research/combos_dec2/search.py        # results.json, log in results.txt (~80 s)
    nice -n 19 python3 research/combos_dec2/probe_leadgap.py # probe_leadgap.txt (diagnostics on the one family that surfaced)
    nice -n 19 python3 research/combos_dec2/combo_diag.py    # combo_diag.json/.txt (can combos be priced?)

## Data and accounting
* 60 complete UTC days, Oct 3 - Dec 1 2026; all 9 series aligned by open_ts. Walk-forward warm-up 14 days, so **46 OOS days (Oct 17 - Dec 1)**.
* 1 contract per leg, taker at the side's ask (YES = yes_ask, NO = 1 - yes_bid) + `kalshi15m.edge.fee`, side ask 5-95c, entry at the
  FIRST minute of the window where the condition holds and the ask is in the band, one bet per market per config, settle 1/0.
  A "basket" (group ALL = 9 coins, ALTS = 7 coins without BTC/ETH) bets every coin of the group whose own condition holds in that
  15-minute window. Days are the unit for every t.
* No data before Oct 2 exists locally, so a blind early-period check is impossible. Instead: (a) a **time-reversed** walk-forward
  (select on later days, score earlier ones) with its own null, and (b) each config's first-14-day numbers (these days were in the
  forward selection's priors, so not blind).

## What was tested: 114,048 configs (86,382 with >= 100 bets)
Config = signal x cut (4) x kind (6: follow / fade both tails, positive tail -> YES or NO, negative tail -> YES or NO) x side-ask band
(5-30, 30-50, 50-70, 70-96, 20-80, 5-96c) x minute window (1-3, 4-7, 8-11, 12-14, 1-14, 4-13) x group (9 coins, ALL, ALTS).
All cut points fixed in advance. Every signal is cross-market (`om(x)` = mean over the other 8 coins at the same minute):

| signal | definition |
|---|---|
| dz_mid | logit(own mid) - om(logit mid): implied-probability disagreement / outlier coin |
| dret | own normalized move since open - om(same) |
| bret | om(normalized move since open): the basket's move |
| bz | om(logit mid): the basket's implied direction |
| lag1 / lag3 | om(1- / 3-min normalized return) - own: catch-up of a lagging coin |
| bdm1 / bdm3 | om(1- / 3-min mid change) - own: the other Kalshi books moved, this one did not |
| agree | #others with mid > 0.5 - #others with mid < 0.5 (basket agreement) |
| prevres | previous window: #others settled YES - #others settled NO |
| prevb | previous window: om(normalized return) |
| leadgap | mean BTC/ETH normalized move since open (the other one for BTC/ETH) - own |

Pairs (YES on one coin + NO on another) are the sum of two legs, so they are covered by the per-coin legs; the group configs are the baskets.

## Results
**Pre-registered hypotheses (no selection, all 60 days)**, each is a clear loser:

| hypothesis | bets | c/bet | t |
|---|---|---|---|
| H1 alts catch up to the basket's 3-min move (ALTS, lag3 >= 1 follow, 20-80c, min 4-13) | 8,954 | -4.94 | -9.6 |
| H2 fade the implied outlier coin (ALL, dz_mid fade >= 1) | 21,172 | -4.01 | -8.3 |
| H3 bet the minority coins with the majority (ALL, agree >= 4 follow) | 36,982 | -3.81 | -8.1 |
| H4 previous-window basket result continues (ALL, prevres >= 4, 30-50c, min 1-3) | 18,898 | -2.18 | -2.9 |
| H5 alts catch up to BTC/ETH's move since open (ALTS, leadgap >= 1 follow) | 7,775 | -6.44 | -9.5 |

**Walk-forward portfolios (46 OOS days):** top-1 t -0.65, top-3 t -0.15, top-5 t -0.55, top-10 +2.39c/bet t 1.52. None significant.

**Single-config pass test** (the same test as research/overnight_search, plus "still positive with +1c per leg"): chosen on > half the
OOS days (top 10 or prior t >= 3), t >= 2.5 on the chosen days, both halves > 0, last 10 days >= 0, >= 100 bets.

| | observed | sign-flip null (20 runs) | demeaned bootstrap null (20 runs) |
|---|---|---|---|
| forward passers | **5** | median 3, range 0-14, 35% of runs >= 5 | median 2.5, range 0-35, 35% of runs >= 5 |
| time-reversed passers | **9** | median 1, range 0-18, 15% of runs >= 9 | - |
| pass both directions | 5 | | |

**The pass count is not clearly above the placebo**, so by the pre-set bar nothing passes. In-sample t range over all configs is
-13.1 .. +4.59 against a luck benchmark of 4.77.

### The one family that surfaced, and why it is not new
4 of the 5 forward passers are `leadgap`, kind pN, side ask 30-50c: "BTC/ETH moved up since the open more than this coin
(in vol units) and the coin's NO costs 30-50c -> buy NO" (mirror: fade the alt's upward drift implied by the leaders).
Best basket version (ALTS, cut 0.5, minutes 4-13): OOS 2,368 bets on chosen days, +4.42c/bet, t 2.88, halves +0.47/+4.08 $/day,
last 10 days +$17.96, 70% of active days up, max DD $9.71, +1c: +3.42c t 2.27, first 14 days +3.37c (1,309 bets).
Using the PREVIOUS minute's signal (guards against spot/quote timestamp skew) it keeps +2.9c/bet (probe_leadgap.txt), and the
"follow" side loses heavily (H5), so the effect looks real: alt books over-react to BTC/ETH moves.
**But the live edge model already trades it:** its pooled coefficients are refz -0.047 (-0.048 more late) and zown +0.047 on top of
the logit(mid) offset, i.e. exactly "fade the leaders' move relative to the coin's own move". The strongest coins for leadgap
(NEAR, SOL) are the live edge-model coins. It is a re-discovery of the live signal, not an add-on, and its pass count is within
the null anyway. The other forward passer (NEAR, bz >= 1 -> NO, minutes 1-3, any price) is a single-coin slice with the same caveat.

### Combos (multi-leg) cannot be priced from local data
Only 8 RFQ quotes exist (research/crypto_combos/quotes.jsonl, one moment on Nov 28, the same leg sets). combo_diag.py compares the
quoted markup over the product of leg asks with the empirical break-even markup (realized P(all legs win) / product of asks):
* 2 legs YES, product 0.61: quote 1.21x vs break-even about 1.16x -> losing.
* 3 legs YES, product 0.51: quote 1.43x vs break-even about 1.28x -> losing.
* 5 legs YES, product 0.34: quote 1.76x vs break-even 1.68-1.85x -> about break-even before the combo fee.
* long-shot all-NO combos (quote floor 0.061 at products 1e-5 - 2e-4): realized joint 0.6-6.8% depending on minute -> no edge after fee.
Market makers price the cross-coin correlation roughly right. With 8 quotes no combo backtest is defensible, so only leg-level baskets
were evaluated.

## Bottom line
No cross-market, basket, pair, previous-window or combo rule passes the bar: the pass count (5 forward, 9 reversed) sits inside the
placebo distribution, the walk-forward portfolios are not significant, and the only consistent effect (fade the leader gap on alts)
is already in the live edge model.
