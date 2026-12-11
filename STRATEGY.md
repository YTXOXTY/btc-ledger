# STRATEGY.md — BTC Ledger bot

## One-line summary

Volatility-normalised multi-asset trend following: buy an asset only when its
trend is strong **relative to its own recent volatility**, ride it with a
trailing stop, and let a portfolio-level drawdown breaker liquidate
everything if equity falls too far — because the score is
`final BTC × (1 − worst drawdown)`, avoiding drawdown is worth as much as
gaining BTC.

## Protocol

- Reads one JSON candle line per 15-minute step per asset (ETH, SOL, RAY,
  quoted in pBTC) on stdin; writes exactly one JSON decision per line on
  stdout (`hold` / `buy N` / `sell N`, N = 20–100); exits on EOF.
- Python 3 standard library only, no randomness, no network, no files.
  All money math is exact integer pBTC arithmetic mirroring the engine;
  floats are used only for log-price signals.
- Runtime on the 864-line practice window: ~0.05 s (limit 300 s).

## Signals (per asset, computed from closes only)

- Log-price EMAs: fast 12 candles (3 h), slow 24 candles (6 h).
- Realised volatility σ: rolling standard deviation of log returns over the
  last 48 candles (12 h).
- **Trend z-score** = (EMA_fast − EMA_slow) / σ.
- **Momentum z-score** = (log close − log close 12 candles ago) / (σ·√12).
- Dividing by the asset's own σ is what makes one threshold work on all
  three assets despite different volatilities (RAY is ~1.5× as volatile as
  ETH per candle), and it is computed online from the data itself — no
  per-asset constants fitted to the practice window.

## Entries

Buy 33% of total holdings when **all** of these hold:

1. At least 48 candles of history seen (warmup — EMAs and σ must be stable).
2. Trend z-score ≥ **1.2** and momentum z-score ≥ **0**.
3. Not in cooldown (8 steps after a stop-loss, 12 steps after any exit).
4. Before step 276 (no new buys in the last 12 steps / 3 h: a late entry
   cannot be exited, since an order on the last step never fills).
5. Not halted by the portfolio breaker (below).
6. The buy is clearly affordable: spend ≤ 98% of (tracked BTC balance −
   spends of buys still waiting to fill), so the engine never rejects it
   for insufficient BTC.

33% is the largest size that still lets all three assets be bought at once
(3 × 33% = 99% of holdings); 36% was tested and is worse, because the third
buy no longer fits in the BTC balance.

## Exits (sell 100% of the position)

Sell everything when **any** of these fires:

- Trend z-score ≤ **−0.5** (trend has reversed).
- Momentum z-score ≤ **−1.0** (sharp 3-hour reversal).
- **Stop-loss:** close falls 3% below the entry fill price.
- **Trailing stop:** close falls 3.5% below the highest close since entry.

After any exit the asset cools down for 12 steps (8 after a stop-loss) so a
single pullback cannot trigger an immediate re-buy.

## Drawdown protection (portfolio level)

The bot tracks its own equity — BTC balance + positions at latest closes,
with fills applied exactly as the engine does them (an order decided on a
line fills at that asset's next candle open, 0.3% fee, integer floor) — and
its running peak. If equity falls **3.5%** below its peak, it liquidates
every position (sell 100% on each asset's next line) and halts new buys for
48 steps. This is the direct defence of the score's `(1 − drawdown)` factor.

## What it deliberately does not do

- No shorting (the protocol has no short side; the safe asset is BTC itself,
  so in a down or choppy market it simply holds BTC and scores ≈ 1.0).
- No per-asset or per-day fitted constants, no calendar effects, no
  hard-coded dates or prices — every threshold is a volatility-normalised
  z-score or a round percentage, chosen on a plateau (see BACKTEST.md), so
  the same rules apply to the unseen final window.
- No leverage, no martingale, no averaging down: one entry per asset at a
  time, fixed 33% size, exits are always full.

## Parameters (defaults in main.py)

| Parameter | Value | Meaning |
|---|---|---|
| FAST / SLOW | 12 / 24 candles | EMA lengths (3 h / 6 h) |
| MOM_N | 12 candles | momentum lookback (3 h) |
| SIG_W | 48 candles | volatility window (12 h) |
| Z_IN / Z_OUT | 1.2 / −0.5 | trend z-score to enter / exit |
| MOM_Z_MIN / MOM_Z_OUT | 0.0 / −1.0 | momentum z-score to enter / exit |
| STOP_PCT | 3% | stop-loss vs entry fill |
| TRAIL_PCT | 3.5% | trailing stop vs peak since entry |
| BUY_PCT | 33% | size per buy (% of total holdings) |
| COOLDOWN / EXIT_COOL | 8 / 12 steps | re-entry bar after stop-loss / any exit |
| WARMUP | 48 steps | history required before trading |
| NO_BUY_AFTER | step 276 | no new buys in the last 12 steps |
| MAX_DD / HALT_STEPS | 3.5% / 48 steps | portfolio breaker |

## Backtest summary

Practice window (2026-12-01 → 12-04, 288 steps): **score 1.0353,
final 1.0547 BTC, worst drawdown 1.83%, 6 trades** (4 buys, 2 sells).
Hold baseline scores 1.0000; the kit's momentum baseline scores 0.6209.
Walk-forward: flat first two days score 1.0000 with zero trades (no whipsaw
losses); the rally day scores 1.0277. Full details in BACKTEST.md.
