"""Tide Runner for make.fun btc-race-24h-20261201-1800: a long-only bot
trading Coinbase Wrapped BTC (CBBTC) against USDC, one minute at a time,
over a 24-hour replay. Paper money only; nothing is traded for real.

What the dev window looks like
------------------------------
The published dev day climbs almost all day: BTC gains +286 bps across
24 hours, opening near $58,778 and closing near $60,463, with an early
dip to $57,832, a top near $61,428 in the late afternoon, and a partial
give-back in the evening. The largest climb out of any trough is +617 bps
and the largest slide off any peak is -193 bps. Holding from the first bar
to the last nets roughly +$25.26 after fees, so the day pays a bot that
rides the uptrend and punishes one that churns: one full-size round trip
costs about 33 bps here (median open depth near $958k, so a $1,000 buy
pushes its own fill about 10 bps each way, on top of 12 bps of fee plus
slippage), while 1-minute bars show no scalp edge above that cost. This
bot therefore takes a handful of full-size rides and banks each one with
a trailing exit instead of trading often.

How it decides
--------------
* It buys with all of its cash when the 60-minute return is above +50 bps
  and the 120-minute return is above +30 bps, the close stands above its
  120-bar integer EMA, no 60-minute return in the last 120 bars fell to
  -150 bps or worse, and at least 30 bars have passed since the last exit.
* It sells everything when the 60-minute return drops below -100 bps, or
  the price has slipped 150 bps under the best close since entry, or
  80 bps under the entry close.
* If it has still never traded by bar 1080 it buys a $25 probe, so the
  entry clears the race's at-least-one-trade bar even on a trendless day.
  Should a genuine rally signal arrive while only the probe is held, it
  spends the rest of its cash to reach full size.
* It opens no new trade after bar 1400.

The numbers above are the Tide Runner settings that already proved
themselves on the previous 24-hour race (dev +$12.20 there, confirmed by
the server). They are carried over unchanged: nothing here was re-fitted
to this dev window.

All decisions use integer arithmetic only (basis points and an integer
EMA). No floats, no clock, no environment, no randomness, so two runs
over the same bars answer byte for byte the same.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- settings (basis points unless noted; money in micro-USDC) ---
ENTRY_R60 = 50               # 60-min return must beat +0.50%
ENTRY_R120 = 30              # 120-min return must beat +0.30%
EXIT_R60 = -100              # exit once the 60-min return drops under -1.00%
TRAIL = 150                  # exit 1.50% below the best close since entry
STOP = 80                    # exit 0.80% below the entry close
COOLDOWN = 30                # bars to wait after an exit before re-entering
EMA_SPAN = 120               # trend filter: close must stand above this EMA
GUARD_SPAN = 120             # look back this far for a sharp recent drop
GUARD_FLOOR = -150           # refuse entry if any 60-min return here is worse
PROBE_AT = 1080              # bar from which a never-traded bot buys a probe
PROBE_SIZE = 25_000_000      # $25 in micro-USDC
LAST_OPEN = 1400             # no new entries in the final stretch
SLIP_LIMIT = 300             # orders are refused beyond this move from the close
PROBE_CAP = 100_000_000      # a position under $100 counts as probe-only


class TideRunner:
    """Remembers the closes, the integer EMA, and the open trade's anchors."""

    def __init__(self):
        self.history = []
        self.ema = None
        self.bought_at = None
        self.best_since_buy = None
        self.exited_at = -10 ** 9
        self.probe_taken = False

    def _return_over(self, span):
        """Return over the last span minutes, in basis points (integer)."""
        count = len(self.history)
        if count <= span:
            return None
        latest = self.history[-1]
        earlier = self.history[-1 - span]
        return (latest - earlier) * 10000 // earlier

    def _worst_hour_return(self):
        """Worst 60-minute return ending anywhere in the last GUARD_SPAN bars."""
        count = len(self.history)
        worst = None
        first = max(60, count - GUARD_SPAN)
        for i in range(first, count):
            r = (self.history[i] - self.history[i - 60]) * 10000 // self.history[i - 60]
            if worst is None or r < worst:
                worst = r
        return worst

    def _indicators(self):
        """The 60- and 120-minute returns plus the guard's worst reading."""
        r60 = self._return_over(60)
        r120 = self._return_over(120)
        worst = self._worst_hour_return() if r60 is not None else None
        return r60, r120, worst

    def _enter_signal(self, bar, close, r60, r120, worst):
        """True when every entry condition holds on this bar."""
        if bar > LAST_OPEN:
            return False
        if ENTRY_R60 >= r60 or ENTRY_R120 >= r120:
            return False
        if close <= self.ema:
            return False
        if self.exited_at + COOLDOWN > bar:
            return False
        if worst is not None and GUARD_FLOOR >= worst:
            return False
        return True

    def _exit_signal(self, close, r60):
        """True when any exit condition holds on this bar."""
        if EXIT_R60 > r60:
            return True
        if self.best_since_buy * (10000 - TRAIL) > close * 10000:
            return True
        if self.bought_at * (10000 - STOP) > close * 10000:
            return True
        return False

    def _buy(self, state, amount):
        return [{"side": "buy", "symbol": SYMBOL,
                 "notional_quote_units": amount,
                 "max_slippage_bps": SLIP_LIMIT}]

    def _sell(self, qty):
        return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                 "max_slippage_bps": SLIP_LIMIT}]

    def decide(self, state):
        """Return the orders for this batch (possibly none)."""
        if state.warming_up:
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.history.append(close)
        if self.ema is None:
            self.ema = close
        else:
            self.ema = (close + close + self.ema * (EMA_SPAN - 1)) // (EMA_SPAN + 1)
        bar = len(self.history) - 1

        held = state.positions.get(SYMBOL)
        qty = held.qty if held is not None else 0
        if qty > 0 and self.bought_at is None:
            # A buy filled on the previous bar: anchor the trade here.
            self.bought_at = close
            self.best_since_buy = close
        if qty == 0:
            if self.bought_at is not None:
                self.exited_at = bar
            self.bought_at = None
            self.best_since_buy = None

        r60, r120, worst = self._indicators()
        if r60 is None or r120 is None:
            return []
        enter = self._enter_signal(bar, close, r60, r120, worst)

        if qty > 0:
            self.best_since_buy = max(self.best_since_buy, close)
            if enter and PROBE_CAP > state.value(SYMBOL, qty):
                # Only the small probe is held and a real rally just fired:
                # top the position up to full size with the remaining cash.
                self.bought_at = close
                self.best_since_buy = close
                return self._buy(state, state.cash)
            if self._exit_signal(close, r60):
                self.exited_at = bar
                return self._sell(qty)
            return []

        if enter:
            self.bought_at = close
            self.best_since_buy = close
            return self._buy(state, state.cash)

        if (not self.probe_taken and bar >= PROBE_AT
                and bar <= LAST_OPEN and EXIT_R60 < r60):
            self.probe_taken = True
            self.bought_at = close
            self.best_since_buy = close
            return self._buy(state, PROBE_SIZE)

        return []


_BOT = TideRunner()


def on_batch(state, batch):
    return _BOT.decide(state)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
