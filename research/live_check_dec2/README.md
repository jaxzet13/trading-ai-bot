# Dec 2 full live check

Since the Dec 1 16:55 restart: 49 real bets, 13 won (prices implied 21.5), -$21.34.
- edge model 40 bets, 9 won (16.8 implied), -$19.57; fv_jump SOL 4 bets +$1.86; fv_tau ZEC 5 bets -$3.63.
- 38 of 49 bets were NO; NO bets 10 won of 17.4 implied.

Parity (walk-forward backtest on corrected data, same coins and period): the backtest made 40 bets too, won 12 vs
15.2 implied, -$3.80 at 1 contract (about -9.5c a bet). 24 bets were shared with live, same side on all 24, and the
backtest lost on them as well (-$4.87). The other 16 live bets came from the broken Dec 1 22:59 refit. Conclusion:
the live bot executes the strategy faithfully; the strategy itself had a losing stretch on these days.

New-strategy search rerun on the corrected data (search_corrected_data.txt): 10 rules pass every test, but 2-60
(median ~25) pass on shuffled data with no edge, and every pass with an earlier-data check lost there. Nothing deployed.
