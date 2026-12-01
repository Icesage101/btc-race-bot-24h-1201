# btc-race-bot-24h-1201

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/Icesage101/btc-race-bot-24h-1201/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/Icesage101/btc-race-bot-24h-1201/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

Tide Runner: a long-only momentum bot that trades Coinbase Wrapped BTC
(cbBTC) against USDC, one minute at a time, in the make.fun
btc-race-24h-20261201-1800 replay. Paper money only; nothing is traded for
real.

## How it trades

The dev window is an uptrend day (BTC +286 bps over 24 hours, $58,777.82
first close to $60,463.23 last close), dipping to $57,832 early before
climbing most of the day, topping near $61,428 and giving some back late.
The biggest rise from a trough is +617 bps and the biggest fall from a
peak -193 bps. Buy-and-hold nets about +$25.26 after fees on this window,
so the day rewards riding the trend rather than scalping: a full-size
round trip costs about 33 bps at this window's pool depth (median open
depth about $958k), and 1-minute bars carry no scalp edge above that
cost. The bot therefore takes a small number of full-size trend rides
and banks them with a trailing exit.

- **Enter, all cash**, when the 60-minute return tops +0.50% and the
  120-minute return tops +0.30%, the close sits above its 120-bar EMA,
  and no 60-minute return in the last 120 bars fell below -1.50%.
- **Exit, everything**, when the 60-minute return falls below -1.00%, or
  the price trails 1.50% below its peak since entry, or 0.80% below the
  entry price.
- **A $25 probe buy** late in the window (bar 1080) if the bot has never
  traded, so the entry always meets the race's at-least-one-trade bar even
  in a trendless window. A real signal after the probe tops the position
  up to full size.

These are the Tide Runner constants validated on the previous 24-hour
race (dev +$12.20 there, server-verified), ported unchanged to this
window: no threshold was re-fitted to this dev window.

Everything is integer arithmetic (basis points, integer EMA). No floats, no
clock, no environment, no randomness, so two runs on the same bars produce
the same orders byte for byte.

## Dev-window backtest

On the published 24-hour dev window (BTC +286 bps): net PnL about
**+$20.28**, 5 trades, max drawdown 2.32%. At doubled fees +$17.81; with
the last 240 bars flattened +$32.21. On a time-reversed copy of the window
it loses about $22.41, and on rebased block-bootstrapped copies it averages
about -$5.98 — momentum has no edge where the rallies have been shuffled
away, so those checks are reported, not hidden.

## Layout

- `main.py` — the bot (Python 3.13, standard library only).
- `vendor/makefun_bars.py` — the kit's protocol shim, copied byte for byte.
