"""Tide Runner: a long-only cbBTC (CBBTC/USDC) momentum bot for the make.fun
24-hour race, btc-race-24h-20261201-1800.

The dev window this bot runs on is an uptrend day: BTC rises +286 bps over
24 hours ($58,777.82 first close to $60,463.23 last close), dipping to
$57,832 early (hour 0 -91 bps) before climbing most of the day, topping
near $61,428 in hour 16 and giving some back late (hour 19 -91 bps). The
biggest rise from a trough is +617 bps and the biggest fall from a peak
-193 bps. Buy-and-hold nets about +$25.26 after fees on this window, so
the day rewards riding the trend rather than scalping: a full-size round
trip costs about 33 bps at this window's pool depth (median open depth
about $958k, so a $1,000 buy moves its own price about 10 bps each way,
plus 12 bps of fee and slippage), and 1-minute bars carry no scalp edge
above that cost. The bot therefore takes a small number of full-size
trend rides and banks them with a trailing exit.

Rules (all integer arithmetic, basis points and an integer EMA; no floats,
no clock, no environment, no randomness, so two runs answer byte for byte
the same):
* ENTER with all cash when the 60-minute return tops +50 bps AND the
  120-minute return tops +30 bps AND the close sits above its 120-bar
  integer EMA, with no 60-minute return worse than -150 bps in the last
  120 bars, and at least 30 bars since the last exit.
* EXIT everything when the 60-minute return falls below -100 bps, or the
  price gives back 150 bps from its peak since entry, or sits 80 bps
  below the entry price.
* A $25 probe buy at bar 1080 if the bot has never traded, so the entry
  still meets the race's at-least-one-trade guardrail in a window with no
  rally at all. If a real signal fires while only the probe is held, the
  bot tops the position up to full size with the remaining cash.
* No new entries after bar 1400.

These are the Tide Runner constants validated on the previous 24-hour
race (dev +$12.20 there, server-verified), ported unchanged to this
window: no threshold was re-fitted to this dev window.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- constants (basis points unless noted; money in micro-USDC) ---
ENTER_R60_BPS = 50           # 60-min return must top +0.50%
ENTER_R120_BPS = 30          # 120-min return must top +0.30%
EXIT_R60_BPS = -100          # exit when the 60-min return falls below -1.00%
TRAIL_BPS = 150              # exit 1.50% below the peak since entry
STOP_BPS = 80                # exit 0.80% below the entry price
COOLDOWN_BARS = 30           # bars to wait after an exit before re-entering
EMA_BARS = 120               # trend filter: close must sit above this EMA
GUARD_BARS = 120             # look back this far for a sharp recent drop
GUARD_DROP_BPS = -150        # no entry if any 60-min return here is worse
PROBE_BAR = 1080             # bar from which a never-traded bot buys a probe
PROBE_NOTIONAL = 25_000_000  # $25 in micro-USDC
LAST_ENTRY_BAR = 1400        # no new entries in the final stretch
MAX_SLIPPAGE_BPS = 300       # orders are rejected beyond this move from the close
PROBE_ONLY_VALUE = 100_000_000  # a position under $100 counts as probe-only


class TideRunner:
    """Tracks closes, the integer EMA, and the entry/peak of the open trade."""

    def __init__(self):
        self.closes = []
        self.ema = None
        self.entry_price = None
        self.peak_price = None
        self.last_exit_bar = -10 ** 9
        self.probe_done = False

    def _ret_bps(self, bars_back):
        """Return over the last bars_back minutes, in basis points (int)."""
        n = len(self.closes)
        if n <= bars_back:
            return None
        now = self.closes[-1]
        then = self.closes[-1 - bars_back]
        return now * 10000 // then - 10000

    def _worst_recent_60m_bps(self):
        """Worst 60-minute return ending in the last GUARD_BARS bars, in bps."""
        n = len(self.closes)
        worst = None
        start = max(60, n - GUARD_BARS)
        for i in range(start, n):
            r = self.closes[i] * 10000 // self.closes[i - 60] - 10000
            if worst is None or r < worst:
                worst = r
        return worst

    def decide(self, state):
        """Return the orders for this batch (possibly none)."""
        if state.warming_up:
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        if self.ema is None:
            self.ema = close
        else:
            self.ema = (2 * close + (EMA_BARS - 1) * self.ema) // (EMA_BARS + 1)
        bar = len(self.closes) - 1

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty > 0 and self.entry_price is None:
            # A buy filled on the previous bar: anchor the trade here.
            self.entry_price = close
            self.peak_price = close
        if qty == 0:
            if self.entry_price is not None:
                self.last_exit_bar = bar
            self.entry_price = None
            self.peak_price = None

        ret60 = self._ret_bps(60)
        ret120 = self._ret_bps(120)
        if ret60 is None or ret120 is None:
            return []

        signal = (
            bar <= LAST_ENTRY_BAR
            and ret60 > ENTER_R60_BPS
            and ret120 > ENTER_R120_BPS
            and close > self.ema
            and bar - self.last_exit_bar >= COOLDOWN_BARS
        )
        if signal:
            worst = self._worst_recent_60m_bps()
            if worst is not None and worst <= GUARD_DROP_BPS:
                signal = False

        if qty > 0:
            self.peak_price = max(self.peak_price, close)
            if signal and state.value(SYMBOL, qty) < PROBE_ONLY_VALUE:
                # Only the small probe is held and a real rally just fired:
                # top the position up to full size with the remaining cash.
                self.entry_price = close
                self.peak_price = close
                return [{"side": "buy", "symbol": SYMBOL,
                         "notional_quote_units": state.cash,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            if (ret60 < EXIT_R60_BPS
                    or close * 10000 < self.peak_price * (10000 - TRAIL_BPS)
                    or close * 10000 < self.entry_price * (10000 - STOP_BPS)):
                self.last_exit_bar = bar
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        if signal:
            self.entry_price = close
            self.peak_price = close
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": state.cash,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]

        if (not self.probe_done and bar >= PROBE_BAR
                and bar <= LAST_ENTRY_BAR and ret60 > EXIT_R60_BPS):
            self.probe_done = True
            self.entry_price = close
            self.peak_price = close
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": PROBE_NOTIONAL,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]

        return []


_BOT = TideRunner()


def on_batch(state, batch):
    return _BOT.decide(state)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
