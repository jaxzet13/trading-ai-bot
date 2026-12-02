# Long-shot / favourite / late-window search, Dec 2 2026: nothing consistent survives

**Bottom line:** 665,280 rules on the 9 Kalshi 15-minute crypto series. None of them gives a consistent, deployable edge
on unseen days once the payoff skew is taken into account. Research only: the live bot reads nothing here. No API calls
were made (data: `data/research_cache/panels_dec2.pkl`).

    nice -n 19 python3 research/longshot_dec2/search.py    # ~3 min -> results.json, results.txt
    nice -n 19 python3 research/longshot_dec2/analyze.py   # ~3 min -> analysis.json, analysis.txt (zone split + rare-event check)
    nice -n 19 python3 research/longshot_dec2/wf_near.py   # ~2 min -> wf_near.json, wf_near.txt (walk-forward of the 95-99c zone)

## Method (fixed before looking at results)
* **Days:** 60 complete UTC days, Oct 3 - Dec 1 2026. Days 1-10 (Oct 3-12) are a **blind early period** that is never
  used for selection. Days 11-24 are walk-forward warm-up. **OOS = 36 days, Oct 27 - Dec 1.**
* **Accounting:** 1 contract, taker at the side's ask (YES = `yes_ask`, NO = `1 - yes_bid`). The bet is placed in the
  first minute of the window where the conditions hold, pays `edge.fee`, one bet per market, and settles at 1/0. Any
  price from 1c to 99c is allowed (the Dec 1 search stopped at 5-95c). The script also computes Kalshi's real 1-lot fee,
  which rounds up to 1c (`fee_rounded`).
* **Rules** = unit x condition x side x side-ask band x minute window:
  * units: 9 coins plus ALL (the 9 coins pooled);
  * 18 bands: 1-2, 3-5, 6-9, 10-14, 15-19, 20-29, 1-9, 1-19, 1-29, 10-29, 70-79, 80-89, 90-94, 95-97, 98-99,
    90-97, 85-94 and 80-97c;
  * 21 windows: each minute 1..14 on its own, plus 1-4, 5-9, 10-14, 1-14, 8-14, 11-14 and 12-14;
  * 88 conditions, all side-signed with fixed cuts:
    * 1/3/5-minute momentum or reversal in vol units;
    * the Kalshi mid's change over 1 and 3 minutes;
    * the side's price at minute 1 ("fallen favourite");
    * the side's max/min mid so far;
    * the vol fair value minus ask and `p_model` minus ask;
    * the BTC (ETH for BTC) 1/3-minute move, and its lag vs the coin's own move;
    * spread, 4-hour blocks, weekend, vol regime, the previous window's move and quote staleness;
    * bounce/fade patterns.
  * 88 x 2 x 18 x 21 x 10 = **665,280 rules** (595,955 place at least one bet).
* **Selection and pass test:** the same test as `research/overnight_search/search.py`. On each OOS day a rule counts as
  chosen if it is in the top 10, or has t >= 3 by day over the earlier days only (at least 30 prior bets). It is scored
  on the days it was chosen. To pass, a rule must meet all of these:
  * chosen on more than half the OOS days;
  * t >= 2.5;
  * both halves > 0;
  * last 10 days >= 0;
  * >= 100 bets;
  * still positive with +1c per bet (this condition is new here).
  The same test is re-run on 20 sign-flip and 20 demeaned-bootstrap null worlds built from the same matrices.
  Walk-forward top-K pooled procedures are reported as well.

## Results
| | real | sign-flip null (20 runs) | demeaned bootstrap null (20 runs) |
|---|---|---|---|
| all 665,280 rules | **462 pass** (393 distinct bet streams) | median 6 (0-54) | median 197 (46-487), 1/20 runs >= 462 |
| rest zone: 1-30c and 70-95c bands (517,440 rules) | **1** | median 4 (0-15) | median 10.5 (1-54) |
| near-certain zone: bands reaching 95-99c (147,840 rules) | **461** | median 0 (0-6) | median 201 (70-552), 2/20 runs >= 461 |

**Long shots (1-30c), both sides, every minute:** these bets lose. Pooled bare cells lose 0.3-2c a bet, mostly with t < -2.
That is the classic favourite-long-shot bias, against the buyer. Only 1 long-shot or mid-favourite rule passes, which is
below the null median, so there is nothing here. (The single rest-zone passer is BNB NO min 10-14 at 80-89c in hours
4-7 UTC. On the 10 early days it made +1.9c a bet with t 0.27, which is noise.)

**Near-certain favourites (95-99c): 461 formal passers, all artefacts of a skewed payoff.**
* A 98-99c bet wins about 99% of the time. Many narrow rules therefore have no losing day in 36 days, which means zero
  variance and day-t of 5-17. The sign-flip null cannot produce such streams, so its count of 0 is not a valid baseline.
* The demeaned bootstrap null, which keeps the skew, passes 70-552 rules. The real 461 is not clearly above that range.
* **Walk-forward, honestly chosen from earlier days only, the zone earns nothing** (`wf_near.txt`, 36 OOS days):

| procedure | bets | losses | c/bet | t | +1c c/bet | 1-lot rounded fee c/bet |
|---|---|---|---|---|---|---|
| top1 | 430 | 5 | +0.19 | 0.36 | -0.81 | -0.71 |
| top5 | 991 | 16 | -0.29 | -0.58 | -1.29 | -1.19 |
| top10 | 1,437 | 24 | -0.33 | -0.92 | -1.33 | -1.23 |
| top50 | 4,333 | 60 | -0.02 | -0.13 | -1.02 | -0.92 |
| all prior t >= 3 | 24,794 | 1,674 | -0.70 | -2.94 | -1.70 | -1.35 |
| all prior t >= 5 | 22,932 | 1,008 | -0.43 | -2.31 | -1.43 | -1.16 |
| bare rule: YES 98-99c, any coin, first minute 5-14 | 8,801 | 114 | +0.17 | 1.40 | -0.83 | -0.73 |

* **The one real-looking effect is too small to trade.** Over all 60 days, YES contracts bought at 98-99c lose a little
  less often than break-even: for example, 76 losses where 95.5 would break even at 99c in minutes 10-14 (Poisson
  p = 0.02). The NO side at the same prices shows nothing.
* That is +0.2 to +0.5c a bet before costs, OOS only +0.17c with t 1.4. It fails the +1c stress test and goes negative
  with Kalshi's 1-lot fee rounding. One loss costs about 98c, the same as 60-100 wins.
* The near-certain passers pooled show +1.6c a bet with 48 losses in 12,913 bets. That number is in-sample, because the
  pass list was chosen using the OOS days themselves.

Walk-forward over all rules (`results.txt`): top1 +0.19c/bet (t 0.36), top3 +0.11c (0.26), top5 -0.29c, top10 -0.33c,
t>=3 pool -0.01c. All of them are noise.

## Verdict
No rule meets the bar honestly. Nothing in the long-shot (1-30c) band, the mid-favourite (70-95c) band or the late
minutes (10-14) is consistent beyond what the null produces. The 95-99c "passers" come from zero-variance t-stats on
rare-loss payoffs, they vanish under walk-forward selection, and the small underlying YES-favourite bias does not
survive 1c of cost. Nothing to deploy.
