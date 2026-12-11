#!/usr/bin/env python3
"""BTC Ledger bot: volatility-normalised multi-asset trend following with
stop-loss, trailing take-profit and a portfolio drawdown circuit breaker.

Own design (not a copy of any baseline). Standard library only, deterministic:
no randomness anywhere, no floats in money math (all pBTC integers), floats
only for log-price signals.

Protocol (agent-fun/btc-ledger/v1): one JSON candle line in on stdin per
15-minute step per asset (ETH, SOL, RAY, quoted in pBTC), exactly one JSON
decision line out per line in, then exit on EOF.

Strategy, per asset:
  - log-price EMAs (fast/slow) and an N-step momentum, each divided by the
    asset's own recent realised volatility (rolling std of log returns), so
    thresholds mean the same thing on ETH, SOL and RAY despite different
    volatilities, and no threshold is fitted to one asset's history.
  - Buy BUY_PCT of total holdings when the trend z-score clears Z_IN and
    momentum is positive; sell everything when the trend z-score falls to
    Z_OUT, momentum turns clearly negative, the price falls STOP_PCT below
    the entry fill, or trails TRAIL_PCT below its peak since entry.
  - After a stop-loss, the asset cools down for COOLDOWN steps (no whipsaw
    re-entry). No new buys in the last NO_BUY_AFTER steps (a late entry
    cannot be exited: orders on the last step never fill).
  - Portfolio guard: the bot tracks its own equity (BTC balance + positions
    at latest closes, mirroring the engine's integer rules). If equity falls
    MAX_DD below its running peak it liquidates every position and halts new
    buys for HALT steps. The score is final BTC x (1 - worst drawdown), so
    capping drawdown is worth as much as gaining BTC.

Fill tracking: an order decided on a line fills at the open of that asset's
next candle. The bot applies the fill when that asset's next line arrives
(t == decided t + 15 min), using the line's open and the engine's exact
integer formulas, so its balance/position bookkeeping matches the replay.
"""

import json
import math
import os
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
FEE_NUM = 9970
FEE_DEN = 10000


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


# --- parameters (defaults chosen for robustness across regimes; see STRATEGY.md) ---
FAST = _env_int("LEDGER_FAST", 12)          # fast EMA length, candles
SLOW = _env_int("LEDGER_SLOW", 24)         # slow EMA length, candles
MOM_N = _env_int("LEDGER_MOM_N", 12)       # momentum lookback, candles
SIG_W = _env_int("LEDGER_SIG_W", 48)       # volatility window, candles
Z_IN = _env_float("LEDGER_Z_IN", 1.2)      # trend z-score to enter
Z_OUT = _env_float("LEDGER_Z_OUT", 0.0)    # trend z-score to exit
MOM_Z_MIN = _env_float("LEDGER_MOM_Z_MIN", 0.0)  # momentum z-score to enter
MOM_Z_OUT = _env_float("LEDGER_MOM_Z_OUT", -1.0)  # momentum z-score to exit
STOP_PCT = _env_float("LEDGER_STOP", 0.03)       # stop-loss vs entry fill
TRAIL_PCT = _env_float("LEDGER_TRAIL", 0.035)      # trailing stop vs peak since entry
BUY_PCT = _env_int("LEDGER_BUY_PCT", 33)   # % of total holdings per buy
COOLDOWN = _env_int("LEDGER_COOLDOWN", 8)  # steps barred after a stop-loss
EXIT_COOL = _env_int("LEDGER_EXIT_COOL", 12)  # steps barred after any exit
WARMUP = _env_int("LEDGER_WARMUP", 48)     # steps of history before trading
NO_BUY_AFTER = _env_int("LEDGER_NO_BUY_AFTER", 276)  # step index: no new buys at/after
MAX_DD = _env_float("LEDGER_MAX_DD", 0.035)  # portfolio drawdown that trips the breaker
HALT_STEPS = _env_int("LEDGER_HALT", 48)   # steps the breaker halts new buys

HOLD = {"action": "hold"}
ASSETS = ("ETH", "SOL", "RAY")


class AssetState:
    __slots__ = ("closes", "ema_f", "ema_s", "sq_ret", "rets", "n",
                 "qty", "entry_open", "peak_close", "pending", "cool",
                 "latest_close")

    def __init__(self):
        self.closes = []          # log closes, most recent last (bounded)
        self.ema_f = None
        self.ema_s = None
        self.sq_ret = 0.0         # sum of squared log returns over window
        self.rets = []            # recent squared log returns (bounded)
        self.n = 0
        self.qty = 0              # position, 10^-12 units
        self.entry_open = 0       # fill open of current position (pBTC)
        self.peak_close = 0       # highest close since entry (pBTC)
        self.pending = None       # (side, t, spend_or_qty)
        self.cool = 0             # cooldown steps remaining
        self.latest_close = 0

    def update_price(self, close):
        """Feed a new close (pBTC int). Returns log close."""
        lc = math.log(close)
        if self.closes:
            r = lc - self.closes[-1]
            self.rets.append(r * r)
            self.sq_ret += r * r
            if len(self.rets) > SIG_W:
                self.sq_ret -= self.rets.pop(0)
        self.closes.append(lc)
        if len(self.closes) > max(SLOW, MOM_N, SIG_W) + 2:
            self.closes.pop(0)
        af = 2.0 / (FAST + 1)
        a_slow = 2.0 / (SLOW + 1)
        self.ema_f = lc if self.ema_f is None else af * lc + (1 - af) * self.ema_f
        self.ema_s = lc if self.ema_s is None else a_slow * lc + (1 - a_slow) * self.ema_s
        self.n += 1
        self.latest_close = close
        if self.qty > 0 and close > self.peak_close:
            self.peak_close = close
        return lc

    def sigma(self):
        n = len(self.rets)
        if n < 8:
            return 0.0
        return math.sqrt(self.sq_ret / n)

    def trend_z(self):
        sig = self.sigma()
        if sig <= 0.0 or self.ema_f is None:
            return 0.0
        return (self.ema_f - self.ema_s) / sig

    def mom_z(self):
        sig = self.sigma()
        if sig <= 0.0 or len(self.closes) <= MOM_N:
            return 0.0
        return (self.closes[-1] - self.closes[-1 - MOM_N]) / (sig * math.sqrt(MOM_N))


class Bot:
    def __init__(self):
        self.btc = PBTC
        self.assets = {a: AssetState() for a in ASSETS}
        self.step = -1
        self.last_t = None
        self.equity_peak = PBTC
        self.halt_until = -1

    # --- bookkeeping mirroring the engine's integer rules ---
    def resolve_pending(self, a, st, t, open_):
        """Apply (or drop) the pending order for asset a on this line."""
        p = st.pending
        if p is None:
            return
        side, pt, amt = p
        if t == pt + STEP_MS:
            if side == "buy":
                qty = (amt * FEE_NUM // FEE_DEN) * PBTC // open_
                if qty > 0:
                    self.btc -= amt
                    st.qty += qty
                    st.entry_open = open_
                    st.peak_close = open_
            else:  # sell
                qty = amt
                gross = qty * open_ // PBTC
                self.btc += gross * FEE_NUM // FEE_DEN
                st.qty -= qty
        # t != pt + STEP_MS (gap or last step): order never filled; drop it.
        st.pending = None

    def equity(self):
        # A pending buy's BTC is still in self.btc until its fill (the
        # engine only deducts it at the fill), so it is already counted;
        # nothing extra is added for pending orders. The small gap vs the
        # engine's E (a pending fill from a previous step has already
        # happened there) is ~one candle's move on one spend, far below
        # any threshold this equity feeds.
        e = self.btc
        for a, st in self.assets.items():
            if st.qty > 0 and st.latest_close:
                e += st.qty * st.latest_close // PBTC
        return e

    def available_btc(self):
        """BTC the engine would have free for a new buy: our balance less
        spends of buys still waiting to fill (they have all filled by now
        in the engine, so subtract them), plus proceeds of sells waiting
        (valued at their latest close less the fee)."""
        b = self.btc
        for a, st in self.assets.items():
            if st.pending is None:
                continue
            if st.pending[0] == "buy":
                b -= st.pending[2]
            else:
                b += (st.pending[2] * st.latest_close // PBTC) * FEE_NUM // FEE_DEN
        return b

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
        if asset not in self.assets or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isdigit()
                and isinstance(close, str) and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        st = self.assets[asset]
        if self.last_t is None or t > self.last_t:
            self.step += 1
            self.last_t = t
        self.resolve_pending(asset, st, t, o)
        st.update_price(k)
        if st.cool > 0:
            st.cool -= 1

        # portfolio guard on our own equity
        e = self.equity()
        if e > self.equity_peak:
            self.equity_peak = e
        breaker = e < self.equity_peak * (1.0 - MAX_DD)

        if breaker:
            self.halt_until = self.step + HALT_STEPS
            if st.qty > 0:
                st.pending = ("sell", t, st.qty)
                return {"action": "sell", "pct": 100}
            return HOLD

        if st.qty > 0:
            # --- exits ---
            tz = st.trend_z()
            mz = st.mom_z()
            stop_hit = k < st.entry_open * (1.0 - STOP_PCT)
            trail_hit = st.peak_close > 0 and k < st.peak_close * (1.0 - TRAIL_PCT)
            if stop_hit:
                st.cool = COOLDOWN
            if tz <= Z_OUT or mz <= MOM_Z_OUT or stop_hit or trail_hit:
                st.pending = ("sell", t, st.qty)
                if not stop_hit:
                    st.cool = EXIT_COOL
                return {"action": "sell", "pct": 100}
            return HOLD

        # --- entries ---
        if st.n < WARMUP or self.step >= NO_BUY_AFTER or self.step <= self.halt_until:
            return HOLD
        if st.cool > 0:
            return HOLD
        tz = st.trend_z()
        mz = st.mom_z()
        if tz >= Z_IN and mz >= MOM_Z_MIN:
            spend = e * BUY_PCT // 100
            avail = self.available_btc()
            reserved = sum(s.pending[2] for s in self.assets.values()
                           if s.pending is not None and s.pending[0] == "buy")
            # Safety margin: our fill estimates are approximate; only buy
            # when clearly affordable so the engine never rejects us.
            if spend > (avail - reserved) * 98 // 100:
                return HOLD
            if spend <= 0:
                return HOLD
            st.pending = ("buy", t, spend)
            return {"action": "buy", "pct": BUY_PCT}
        return HOLD


def main():
    bot = Bot()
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
