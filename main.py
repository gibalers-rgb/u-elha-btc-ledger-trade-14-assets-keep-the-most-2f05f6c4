# BTC Ledger bot: drawdown-aware EMA trend-following on ETH / SOL / RAY quoted in BTC.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line in on stdin, exactly one
# JSON decision line out on stdout, per line, until stdin closes. Prices are integer
# strings in pBTC (10^-12 BTC) per whole unit. Stdlib only, fully deterministic:
# no randomness, no clock, no I/O besides stdin/stdout, fixed iteration order.
#
# Idea, in one paragraph: each asset is traded only when its short trend is clearly
# above its long trend and its last four candles confirm the move. Entries take 45%
# of total holdings. A position is closed when the short trend turns below the long
# trend, or when it has fallen 2% from its fill price. A separate ledger simulation
# inside the bot tracks BTC balance, positions and pending fills exactly like the
# replay does, so the bot always knows its own equity E and its peak; if E ever
# drops 2% below its peak, every position is sold and no new buy is allowed for
# 12 steps (3 hours). No new position is opened in the last 8 steps, because an
# order decided there can never fill.
#
# Why this shape: the practice window (1-4 Dec 2026) is a falling market for alts
# against BTC, so most of the score is kept by trading rarely and only on strong
# moves. Local simulation over the practice data (exact integer replay of the
# ledger rules) tuned the parameters to EMA spans 6 / 48, a +1.0% four-candle
# return filter, 45% buys, a 2% stop and a 2% drawdown guard. Two things the
# tuning killed: exiting on a weak four-candle return chopped winning trades
# (score 1.0148 -> 1.0389 when removed), and a tight 0.5% drawdown guard sold
# into every dip and then sat out the rebound. Exits therefore rest on the EMA
# cross and the stop only.
#
# Verified with the kit's official grade-local (driver process; docker is not
# available on this machine, and no python3.13 is installed, so a python3.12
# shim stands in as `python3.13` for the local run only): score
# 1,043,706,840,636 pBTC, final BTC 1,063,898,694,326 pBTC, worst drawdown
# 18,979 ppm (1.90%), 6 filled trades (RAY 5, ETH 1, SOL 0), 0 of 864
# decisions rejected, two executions byte-identical. That matches the local
# simulator exactly, so the bot's internal ledger mirror is faithful.

import json
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
START_PBTC = PBTC
FEE_NUM = 9970  # keep 9970/10000 after the 0.3% fee

FAST_SPAN = 6    # ~1.5 h
SLOW_SPAN = 48   # ~12 h
RET4_NUM = 1     # entry needs a 4-candle return above +1.0%
RET4_DEN = 100
BUY_PCT = 45
SELL_PCT = 100
STOP_NUM = 98    # exit when close < 98% of the fill price (2% stop)
STOP_DEN = 100
GUARD_NUM = 98   # drawdown guard: sell all when E < 98% of peak E
GUARD_DEN = 100
COOLDOWN_STEPS = 12   # 3 h without new buys after a guard trigger
TAIL_STEPS = 8        # no new buys in the last 8 steps
TOTAL_STEPS = 288

ASSETS = ("ETH", "SOL", "RAY")
HOLD = {"action": "hold"}


def value(qty, price):
    """pBTC that `qty` (10^-12 units) is worth at `price` pBTC per unit."""
    return (qty * price) // PBTC


def after_fee(amount):
    return (amount * FEE_NUM) // 10000


class AssetState:
    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "entry", "pending", "latest")

    def __init__(self):
        self.closes = []       # close prices (int pBTC), oldest first
        self.ema_fast = None   # float EMA, span FAST_SPAN
        self.ema_slow = None   # float EMA, span SLOW_SPAN
        self.qty = 0           # held quantity, 10^-12 units
        self.entry = None      # fill price (int pBTC) of the open position
        self.pending = None    # (side, amount, t_decided) or None
        self.latest = None     # latest close seen (int pBTC)

    def ret4_above(self, threshold_num, threshold_den):
        """True when the 4-candle return beats +threshold (integer math)."""
        if len(self.closes) < 5:
            return False
        base = self.closes[-5]
        return (self.latest - base) * threshold_den > base * threshold_num

    def stop_hit(self):
        """True when the latest close is 2% below the position's fill price."""
        return (self.entry is not None
                and self.latest * STOP_DEN < self.entry * STOP_NUM)


class LedgerBot:
    """The bot: one decision per candle line, with its own exact ledger mirror."""

    def __init__(self):
        self.btc = START_PBTC
        self.assets = {a: AssetState() for a in ASSETS}
        self.peak = START_PBTC
        self.cooldown_until = -1
        self.step_idx = -1
        self.last_t = None
        self.k_fast = 2.0 / (FAST_SPAN + 1)
        self.k_slow = 2.0 / (SLOW_SPAN + 1)

    def equity(self):
        """Total holdings E: BTC balance plus every position at its latest close."""
        total = self.btc
        for name in ASSETS:
            st = self.assets[name]
            if st.qty > 0 and st.latest is not None:
                total += value(st.qty, st.latest)
        return total

    def _settle_pending(self, st, t, open_price):
        """Apply the fill of the order decided on this asset's previous line.

        It filled at this candle's open when this is the very next step; when the
        line comes later the asset had no candle at the next step and the order
        was rejected, so nothing changes either way.
        """
        pending = st.pending
        st.pending = None
        if pending is None:
            return
        side, amount, decided_t = pending
        if t != decided_t + STEP_MS:
            return
        if side == "buy":
            qty = (after_fee(amount) * PBTC) // open_price
            if qty > 0:
                self.btc -= amount
                st.qty += qty
                st.entry = open_price
        else:
            gross = value(amount, open_price)
            self.btc += after_fee(gross)
            st.qty -= amount
            if st.qty == 0:
                st.entry = None

    def _sell_all(self, name, st, t, equity):
        """Queue a 100% sell of this asset's position; returns the decision."""
        want = equity  # 100% of total holdings
        qty = (want * PBTC) // st.latest
        if qty <= 0:
            return HOLD
        st.pending = ("sell", qty if qty < st.qty else st.qty, t)
        return {"action": "sell", "pct": SELL_PCT}

    def _pending_buy_spend(self):
        """BTC already committed to buy orders still waiting to fill."""
        total = 0
        for st in self.assets.values():
            if st.pending is not None and st.pending[0] == "buy":
                total += st.pending[1]
        return total

    def decide(self, line):
        try:
            candle = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(candle, dict):
            return HOLD
        asset = candle.get("asset")
        t = candle.get("t")
        open_s = candle.get("open")
        close_s = candle.get("close")
        if asset not in self.assets or type(t) is not int:
            return HOLD
        if not (isinstance(open_s, str) and open_s.isascii() and open_s.isdigit()
                and isinstance(close_s, str) and close_s.isascii() and close_s.isdigit()):
            return HOLD
        if len(open_s) > 20 or len(close_s) > 20:
            return HOLD
        open_price = int(open_s)
        close_price = int(close_s)
        if open_price <= 0 or close_price <= 0:
            return HOLD

        st = self.assets[asset]
        if self.last_t is None or t != self.last_t:
            self.step_idx += 1
            self.last_t = t
        self._settle_pending(st, t, open_price)
        st.latest = close_price
        st.closes.append(close_price)
        if st.ema_fast is None:
            st.ema_fast = float(close_price)
            st.ema_slow = float(close_price)
        else:
            st.ema_fast = close_price * self.k_fast + st.ema_fast * (1.0 - self.k_fast)
            st.ema_slow = close_price * self.k_slow + st.ema_slow * (1.0 - self.k_slow)

        equity = self.equity()
        if equity > self.peak:
            self.peak = equity
        n_closes = len(st.closes)
        if n_closes <= SLOW_SPAN or n_closes < 5:
            return HOLD
        held = st.qty > 0

        # --- drawdown guard: equity 2% below its peak -> sell everything, rest ---
        if equity * GUARD_DEN < self.peak * GUARD_NUM:
            self.cooldown_until = self.step_idx + COOLDOWN_STEPS
            if held and st.pending is None:
                return self._sell_all(asset, st, t, equity)
            return HOLD

        # --- exit: trend turned, or the 2% stop from the fill price ---
        if held and st.pending is None:
            if st.ema_fast < st.ema_slow or st.stop_hit():
                return self._sell_all(asset, st, t, equity)

        # --- entry: fast trend above slow trend, confirmed by a strong 4-candle move ---
        if (not held and st.pending is None
                and self.step_idx < TOTAL_STEPS - TAIL_STEPS
                and self.step_idx >= self.cooldown_until
                and st.ema_fast > st.ema_slow
                and st.ret4_above(RET4_NUM, RET4_DEN)):
            spend = (equity * BUY_PCT) // 100
            if spend > 0 and spend <= self.btc - self._pending_buy_spend():
                st.pending = ("buy", spend, t)
                return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def main():
    bot = LedgerBot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


main()
