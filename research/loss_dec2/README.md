# Dec 1-2 loss post-mortem

Model bets since the Dec 1 16:55 restart: 33 settled, 8 won (the bets' own prices implied ~13.4 wins, the model claimed ~15.6).

| group | bets | won | wins implied by price | P&L |
|---|---|---|---|---|
| before the Dec 1 22:59 refit | 8 | 4 | 3.8 | +$0.13 |
| after the 22:59 refit | 25 | 4 | 9.6 | -$14.71 |
| bets on the underdog | 25 | 3 | 8.4 | -$15.12 |
| bets on the favourite | 8 | 5 | 4.9 | +$0.54 |
| against the spot fair value | 20 | 3 | 6.5 | -$10.16 |

Cause: the 22:59 refit was the first after the container wipe. It trained on the rebuilt history, where the
spot prices for the thin coins (NEAR, BNB, DOGE, HYPE) came from exchange candles instead of the trade-built
bars the live bot uses, and on only ~35 days. That model added BNB and ETH and mostly bought cheap underdogs
the market and the spot price both disagreed with. Size was 3x for part of the night, which made it worse.

Fix (Dec 2 11:23 UTC): restored the pre-wipe model (trained Dec 1 11:10, live NEAR/SOL/XRP), touched STOP_EDGE
so the loop cannot refit on the mismatched data, un-paused XRP (its pause came from the bad model).
Before refits resume, the thin-coin spot history must be rebuilt from trades (fwdscore.TB_DIR).
Roll back: git show 0417cda8:kalshi15m/edge_model.json > kalshi15m/edge_model.json; rm STOP_EDGE.
