# New models + microstructure signals (Dec 2 2026): nothing passes. Nothing to deploy.

Research only. Nothing in kalshi15m/ or the live configs was touched. No Kalshi API calls (cached panels
`data/research_cache/panels_dec2.pkl` + local Coinbase spot only).

## Setup (fixed before looking at results)
- Data: 9 series, Oct 2 - Dec 2 2026. Flat table = `edge.rows(pan)` plus 22 extra columns (`common.py: MICRO`), each built
  only from minutes <= the bet minute (the minute-j Kalshi candle and Coinbase bar end exactly at the decision time).
- Walk-forward exactly like `edge.walk_predict`: fit on the 35 days before day d, refit every 3 days, first 28 days are
  training only. Unseen test days: **33 complete days, Oct 30 - Dec 1** (Dec 2 is partial and dropped).
- Bets: `edge.bets` (first minute 4-13 where predicted win prob - ask - fee >= 0.04; side price 5-95c; one bet per
  market; YES at yes_ask, NO at 1 - yes_bid, + `edge.fee`).
- Bar: >= 100 bets; day-level t >= 2.5; both halves > 0; last 10 days >= 0; still > 0 with +1c per bet; for a model,
  beat the live ridge model on the same days in both halves; for searches, passers clearly above placebo.
- Universes: `all9` (all coins, no hindsight), `coinsel` (coin trades on test day i only if its own OOS day-t over
  days < i is >= 1.5, held while >= 0.5; scored from day 8), `live3` = NEAR/BNB/SOL (picked with hindsight, reference only).

## Baseline: the live ridge edge model on these 33 days
| universe | bets | c/bet | t | halves $ | last10 $ | +1c $ | days up | maxDD $ |
|---|---|---|---|---|---|---|---|---|
| all9 | 2866 | +3.21 | 2.50 | +49.8 / +42.2 | +8.4 | +63.4 | 69.7% | 17.4 |
| coinsel | 1120 | +3.86 | 2.41 | +16.5 / +26.8 | +16.7 | +32.1 | 69.2% | 12.4 |
| live3 (hindsight) | 1395 | +5.15 | 4.67 | +36.2 / +35.6 | +17.1 | +57.9 | 81.8% | 2.9 |

## 1. New models (`models.py`, `evaluate.py` -> results_models.json)
All start from logit(mid) and learn only the correction. Log-loss on unseen rows (minutes 4-13): market 0.52029,
ridge 0.51951, ridge_micro 0.52033, gbm_base 0.51964, gbm_micro 0.52119, gbm_coin 0.52390, blend 0.51963.
Only the live ridge beats the market's own price by a meaningful margin; every richer model is worse out of sample.

| model (all9) | bets | c/bet | t | halves $ | vs ridge halves $ | pass |
|---|---|---|---|---|---|---|
| ridge_micro (21 + 14 micro + 4 interactions) | 5511 | +1.69 | 2.07 | +63.6 / +29.6 | +13.8 / -12.6 | no |
| gbm_base (LightGBM, 21 feats + minute + coin) | 1989 | +2.94 | 1.64 | +36.8 / +21.8 | -13.0 / -20.5 | no |
| gbm_micro (+ all micro) | 5251 | +0.24 | 0.21 | +4.7 / +8.0 | -45.1 / -34.3 | no |
| gbm_coin (one GBM per coin) | 10735 | +0.40 | 0.70 | +48.5 / -5.4 | -1.3 / -47.6 | no |
| blend ridge+gbm_micro (logit avg) | 2303 | +3.73 | 2.47 | +48.7 / +37.1 | -1.1 / -5.2 | no |

No model beats ridge in both halves in any universe (live3 and coinsel included; see results.json).

## 2. Filters on the ridge bets (`filters.py` -> results_filters.json)
- **Regime / quote / time grid** (142 fixed-cut filters: BTC 1h/4h trend strength and direction vs the bet, own
  momentum, previous window, spot-fair-value agreement, spread, staleness, volume, price band, minute, side, edge size,
  minute-1 open gap, mid lag vs fair value, vol disagreement, hour blocks, trailing 1/3/7-day model P&L).
  Genuine passers (pass bar AND improve both halves): **all9 0 (placebo 1.6 per rep, max 5); live3 0 (placebo 1.4, max 4).**
  Walk-forward-selected filter: picked "none" on 21 of 23 days; worse than unfiltered (t 2.14 vs 2.48).
- **Agreement / meta** (keep a ridge bet only if gbm_micro / ridge_micro / gbm_base also gives the side >= 0 or >= 2c
  edge): raises c/bet a little but always loses total $ in both halves vs unfiltered; none passes on all9.
- **Meta-label** (logistic, offset logit(price), trained on the ridge's own earlier OOS bets): all9 762 bets +4.77c t 2.10,
  half2 +7.1, loses to unfiltered in both halves.

## 3. One microstructure feature at a time (`addon.py` -> results_addon.json; `fav_check.py` -> results_fav.json)
20 features (spread change, mid change 1/3m, mid lag vs fair value 1/3m, minute-1 gap vs fair value, minute-1 mid,
BTC-Kalshi mid moves and lag, BTC 1h/4h trend, intra-minute ask dip / bid pop, spread/staleness/volume/|mid-0.5| x dl,
hour) each added to the live ridge, vs a permuted (information-free) copy of the same feature.
**Genuine passers: real 6 vs placebo 6 (all9); real 1 vs placebo 6 (live3).** The adding of noise alone "beats" ridge
in both halves 28% of the time (60 null draws), which is the honest noise floor for this comparison.
Best real feature, `fav` x dl, diff-t +2.78 vs ridge: the max of 20 null features reaches that 36% of the time; its
pooled coefficient flips sign across the 12 refits (-0.02..+0.016, i.e. ~0); the gain vanishes at thr 0.03 and 0.05.
It is noise.

## Verdict
No new model, filter, meta-label or microstructure feature honestly passes. The microstructure features
(quote dynamics, staleness, open gap, time of day, BTC regime) carry no out-of-sample information beyond what the live
ridge already uses. Regime filters that "would have skipped losing days" do not survive walk-forward selection, and the
fixed grid produces fewer passers than random skipping. Keep the current model; do not add any of these.

## Rerun
    L=<dir with lightgbm>  # pip install --target $L lightgbm  (then remove $L/numpy so the system numpy is used)
    cd research/models_dec2
    PYTHONPATH=$L nice -n 19 python3 models.py      # ~5 min, writes _p_*.npy (walk-forward predictions) + _tdays.npy
    nice -n 19 python3 evaluate.py; nice -n 19 python3 filters.py
    PYTHONPATH=$L nice -n 19 python3 addon.py; PYTHONPATH=$L nice -n 19 python3 fav_check.py
(_rows_cache.pkl is a regenerated cache, deleted to save space; the _p_*.npy walk-forward predictions are kept.)
