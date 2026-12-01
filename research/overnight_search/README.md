# Overnight search, Dec 1 2026: 1.45 M new add-on rules. Formally 24 pass, but that many pass by luck alone. Nothing to deploy

Question: is there any NEW deterministic rule, on any of the 9 Kalshi 15-minute crypto series, that adds profit
**on unseen days** to what is live now? Live now means the edge model on NEAR/SOL/XRP (thr 0.04, minutes 4-13) plus
fv_tau:KXZEC15M:10 and fv_jump:KXSOL15M:2.

`PANEL_CACHE=<pan.pkl> nice -n 19 python3 research/overnight_search/search.py` (2 worker processes, about 7 min with
`NNULL=20`) writes `results.json`. The console log is in `results.txt`. Research only: the live bot reads nothing here.

## Method
* **Data:** all stored panels up to Nov 30 (Dec 1 dropped because the day is incomplete). Test days are the edge model's 62
  walk-forward days, Sep 28 - Nov 30. A warm-up of 14 days leaves **48 out-of-sample days (Oct 12 - Nov 30)**.
* **Accounting:** 1 contract, taker at the side's ask (YES = yes_ask, NO = 1 - yes_bid) in the first minute of the window
  where the conditions hold, `edge.fee`, side price 5-95c, one bet per market. **Add-on:** a bet counts only in markets
  where neither the live edge model (walk-forward predictions) nor either live rule bets. The live set alone made $2.09/day here.
* **Candidates** = coin x condition x side x side-price band x minute window. All cut points are fixed in advance, with no
  quantiles taken from the data.
  * Singles: 443 conditions x 2 sides x 11 bands x 12 windows.
  * Pairs: 1,392 pairs of tail conditions on different features x 2 sides x 4 bands x 4 windows.
  * That makes 161,496 per coin and **1,453,464 in total** (1,372,536 place at least one add-on bet).
  * Angles covered:
    * cross-coin lead/lag: BTC/ETH spot moves over 1 and 3 min, their gap to this coin's own move, the BTC Kalshi market's
      mid moves, and that market's lag behind them;
    * momentum and reversal: 1/3/5-minute moves, the move since the open, the previous window;
    * distance to strike in vol units, vol fair value minus mid, and the lag of the mid's change behind the fair value's change;
    * spread and quote staleness;
    * hour (each hour and 4-hour blocks) and weekend;
    * vol regime;
    * the edge model's walk-forward edge at per-coin thresholds 0-12c on all 9 coins;
    * bare price band x minute x side cells (favourite / long-shot bias).
* **Luck benchmark:** sqrt(2 ln S) = **5.33**. Over all 62 days, the top in-sample t is 6.95, and the 99.9th percentile
  of t among configs with 100 or more bets is 2.84.
* **Walk-forward:** on each OOS day, rank every config by its day-level t over all earlier test days (days without bets
  count 0, at least 30 prior bets). The procedures take the top-K, or every config with prior t >= 3, then pool the
  chosen configs' bets with one per market. Only that day is scored.

## Walk-forward add-on, 48 unseen days (1 contract, beyond the live set)

| procedure | bets/day | c/bet | $/day | t | 1st half $/d | 2nd half $/d | last 10 days $ | max DD $ | t with +1c cost |
|---|---|---|---|---|---|---|---|---|---|
| top1 | 2.2 | +3.11 | +0.07 | 1.11 | +0.25 | -0.11 | -0.27 | 3.26 | 0.76 |
| top3 | 5.3 | +0.89 | +0.05 | 0.45 | +0.16 | -0.06 | +1.90 | 4.61 | -0.05 |
| top5 | 7.9 | +1.76 | +0.14 | 1.10 | +0.19 | +0.09 | +3.51 | 6.09 | 0.47 |
| top10 | 13.3 | +0.70 | +0.09 | 0.54 | +0.07 | +0.12 | +5.58 | 9.63 | -0.23 |
| prior t >= 3 (1,496-4,418 configs a day) | 598 | -0.92 | **-5.51** | -3.04 | -7.60 | -3.42 | -33.84 | 264.56 | -6.18 |

The table below is a diagnostic only: the top 5 within each angle (these are extra procedures, so read them with caution).

| angle | bets/day | c/bet | $/day | t |
|---|---|---|---|---|
| edge model, per-coin thr | 8.1 | +2.18 | +0.18 | 1.52 |
| time of day / weekend | 5.9 | +2.05 | +0.12 | 1.44 |
| momentum / reversal | 7.0 | +0.84 | +0.06 | 0.63 |
| cross-coin lead/lag | 7.4 | +0.73 | +0.05 | 0.43 |
| distance / fair-value gap | 3.8 | +0.22 | +0.01 | 0.15 |
| price band x minute x side | 55.3 | -0.04 | -0.02 | -0.07 |
| pairs | 4.0 | -0.64 | -0.03 | -0.35 |
| spread / staleness | 14.2 | -0.89 | -0.13 | -0.78 |
| vol regime | 11.8 | -2.80 | -0.33 | -1.69 |

**No walk-forward procedure earns a significant add-on.** All top-K procedures have t <= 1.1, and the broad "prior t >= 3"
selection loses $5.51/day.

## Single candidates
**The test:** a config is "chosen" on an OOS day if that day it is in the top 10 or has prior t >= 3. It passes if all of these hold:
* chosen on more than 24 of the 48 days;
* t >= 2.5 on the days it was chosen;
* both halves > 0;
* last 10 days >= 0;
* >= 100 bets;
* < 50% of its signals in live-set markets.

Results:
* 13,274 configs were ever chosen, and 999 were chosen on most days (luck benchmark for 999 is 3.72).
* **24 configs pass, which is 22 distinct bet streams.** All of them are new rules with 0-23% overlap with the live set.

**But the pass count is what luck produces.** The same test was run on 20 null worlds with no edge anywhere, and both nulls
keep the correlation between all 1.45 M configs:
* **Sign-flip** (each day's P&L multiplied by one random sign for every config): median 19.5 passers, range 0-181, 8 of 20
  runs at >= 24.
* **Demeaned + day bootstrap** (every config recentred to zero mean per bet, which keeps the skew of 85-95c bets; days
  resampled with replacement): median 31.5 passers, range 0-495, 12 of 20 runs at >= 24.

Further checks on the passers:
* **+1c cost:** 6 of the 24 still meet the bar.
* **Blind early period:** the days before Sep 28 (Aug 31 - Sep 27; SOL back to Apr 1) were never used to choose anything,
  and the live-rule markets are excluded there. Of the passers that can be checked there, only 1 holds up.
* Most passers are 85-95c favourites. Their day-level t looks smooth until a single loss.

| rule (coin, side, minutes, side ask, condition) | days chosen | bets | c/bet | t | halves $/d | last 10 $ | +1c t (passes?) | same cell w/o condition | early period bets / c / t |
|---|---|---|---|---|---|---|---|---|---|
| XRP YES min 2-5 85-95c, klag1 in [-5c,-2c) | 48 | 188 | +6.61 | 4.56 | +0.35/+0.17 | +3.07 | 3.90 yes | -0.69c | 116 / -0.24 / -0.09 |
| **SOL YES min 7-9 85-95c, dmid3 in [-2c,+2c)** | 48 | 113 | +6.26 | 3.87 | +0.15/+0.14 | +2.57 | 3.32 yes | +1.38c | **260 / +3.60 / 2.77** |
| SOL NO min 1-7 70-95c, hour 16-19 UTC & edge >= 0 | 47 | 130 | +8.37 | 3.38 | +0.22/+0.24 | +2.38 | 2.98 yes | -0.33c | n/a |
| NEAR NO min 1-7 85-95c, dmid1 >= +2c | 38 | 124 | +6.08 | 3.19 | +0.17/+0.14 | +0.76 | 2.73 yes | +0.61c | 88 / -1.11 / -0.31 |
| BNB YES min 10-12 85-95c, kl1 in [-5c,-2c) | 44 | 109 | +5.69 | 3.06 | +0.14/+0.12 | +1.00 | 2.59 yes | -0.75c | 68 / +0.50 / 0.13 |
| SOL YES min 7-9 85-95c, eth3 in [-1,-0.5) | 45 | 120 | +5.33 | 3.05 | +0.12/+0.14 | +2.56 | 2.51 yes | +1.38c | 72 / +3.41 / 1.48 |
| 18 more configs (16 distinct; t 2.5-2.9, all fail at +1c) | | | | | | | no | | mostly <= 0 |

How to read the conditions:
* klag1 = the BTC Kalshi mid's 1-minute change minus this market's 1-minute change;
* kl1 / kl3 = the BTC Kalshi mid's 1- / 3-minute change;
* dmid1 / dmid3 = this market's mid change over 1 / 3 minutes;
* eth3 = ETH's 3-minute spot move in vol units;
* edge = the edge model's walk-forward edge for the side.

The full list, with exact definitions, is in `results.json` under `passing`.

## Verdict
There is no evidence of a new add-on. The walk-forward procedures that would actually trade the search earn nothing (t <= 1.1),
or lose (-$5.51/day). The 24 single passers are no more than the 20-30 that luck produces with 1.45 M correlated configs. 21 of
the 22 distinct passers fail the blind early-period check, the +1c check, or both.

The only rule that clears every check is **SOL YES, minutes 7-9, ask 85-95c, SOL market mid within +-2c of its value 3 minutes
earlier**: +6.3c, t 3.9 OOS, t 3.3 with +1c, +3.6c / t 2.8 on 260 bets Apr-Sep. Even so:
* it is 1 survivor out of about 18 checkable rules;
* it is a heavy-tailed 85-95c favourite bet with about 2.4 bets a day;
* the same cell without the filter is only about +1c.

At most it is a paper-track candidate, not a deployment.

## Caveats
* Fills at the decision-minute quote are optimistic. Live fills come about 1 s later. See the +1c column.
* The add-on exclusion uses the walk-forward model rather than the live model's actual bets.
* There are only 48 OOS days, and the luck nulls are wide.
