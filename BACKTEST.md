# BACKTEST.md — practice-window results

## Method

A from-scratch Python replay (`work/replay.py`, not part of the entry)
implements the RULES.txt engine exactly: pBTC integer arithmetic, `floor`
at every step, fills at the next candle's open with the 0.3% fee, total
holdings E = BTC balance + positions at latest closes, final liquidation at
latest closes with fee, score = `floor(F × min(e_t / peak_t))`. It drives
the real `entry/main.py` as a subprocess, lockstep, one line in → one line
out. Sanity check: a hold-only bot scores exactly 1.000000.

The practice data (2026-12-01 00:15Z → 12-04 00:00Z, 288 steps) was
converted from the kit's USDC candles to BTC-quoted candles exactly as the
harness does (`o = floor(o_asset × 10^12 / o_btc)`, same for close; high/low
widened the same way).

## Headline result (final parameters, no overrides)

| Metric | Value |
|---|---|
| Score | **1.035349 BTC** |
| Final BTC | 1.054661 |
| Worst drawdown | 1.831% (18,310 ppm) |
| Filled trades | 6 (4 buys, 2 sells) |
| Hold baseline | 1.000000 (0 trades) |
| Kit momentum baseline | 0.620892 (440 trades, 21.2% drawdown) |

Trades (fill step, asset, side, fill open in pBTC):

| Step | Asset | Side | Fill open |
|---|---|---|---|
| 121 | RAY | BUY | 22,664,000 |
| 142 | RAY | SELL | 22,702,897 |
| 233 | RAY | BUY | 23,044,111 |
| 234 | ETH | BUY | 28,633,671,231 |
| 235 | SOL | BUY | 1,224,584,961 |
| 263 | RAY | SELL | 24,296,016 |

ETH and SOL were still held at the end and liquidated at their latest
closes. The first RAY round-trip is roughly breakeven after fees (+0.17%
gross, ≈ −0.4% net); the rally entries ride the move that starts around
step 224–232 (all three assets +6–10% into step 280).

## Walk-forward validation

The 288 steps were split into three 24-hour slices (96 steps each). Each
slice was run **cold** (fresh bot, 1 BTC, warmup inside the slice), so slice
scores slightly understate the full run (48 of 96 steps are warmup):

| Slice | Market | Score | Trades |
|---|---|---|---|
| 0 (steps 0–95) | flat (−0.3% to −1.9% per asset) | 1.0000 | 0 |
| 1 (steps 96–191) | flat (−1.7% to +0.2%) | 1.0000 | 0 |
| 2 (steps 192–287) | rally (+8.7% to +10.8%) | 1.0277 | 6* |

\* In the full run the 6 trades are split 2 in slice 1 (the RAY round-trip
at steps 121/142, which the cold-start slice run does not see because its
warmup ends at step 144) and 4 in slice 2.

Tuning protocol: parameters were first screened on slice 0 (in-sample: the
entry threshold was set so the flat slices produce **zero** losing trades),
then checked on slices 1 and 2 and on the full window. The final point was
kept only because it sits on a plateau, not a spike (see below).

## Neighbourhood / plateau checks (full-window score)

| Variant | Score | Final | DD | Trades |
|---|---|---|---|---|
| **Chosen (FAST 12, SLOW 24, Z_IN 1.2, BUY 33)** | **1.0353** | 1.0547 | 1.83% | 6 |
| Z_IN 1.1 | 1.0341 | 1.0534 | 1.83% | 6 |
| Z_IN 1.3 | 1.0347 | 1.0540 | 1.83% | 6 |
| Z_IN 1.4 | 1.0206 | 1.0352 | 1.41% | 6 |
| Z_IN 0.9 / 1.0 | 1.0001 / 0.9982 | 1.0227 / 1.0215 | 2.21% / 2.28% | 12 |
| FAST 8 | 1.0059 | 1.0337 | 2.69% | 14 |
| FAST 16 | 1.0122 | 1.0266 | 1.40% | 6 |
| SLOW 18 | 1.0071 | 1.0214 | 1.40% | 6 |
| SLOW 32 | 1.0000 | 1.0310 | 3.00% | 13 |
| SLOW 48 | 1.0127–1.0230 | 1.0300–1.0385 | 1.68% | 7–11 |
| BUY 25 | 1.0268 | 1.0414 | 1.40% | 6 |
| BUY 30 | 1.0322 | 1.0497 | 1.67% | 6 |
| BUY 36 | 1.0234 | 1.0393 | 1.53% | 6 |
| MOM_N 24 | 1.0366 | 1.0572 | 1.95% | 5 |
| TRAIL 5% / STOP 5% / MAX_DD 2.5–5% / Z_OUT −0.25…−1.0 | 1.0353 (unchanged) | — | — | 6 |

Reading:

- **Z_IN is the sensitive knob.** 1.1–1.3 all score ≈ 1.034–1.035 (plateau);
  below 1.0 the flat slices start whipsawing (12 trades, slice scores
  0.96–0.99); at 1.4 entries come too late. 1.2 is the middle of the plateau.
- **FAST 8 and SLOW 32 are clearly worse** (more trades, more drawdown) —
  the chosen 12/24 is not a lucky spike between bad neighbours; it is the
  calm region.
- **BUY 33 > 30 > 25** on the rally, and 36 is worse because 3 × 36% no
  longer fits in the BTC balance, so the third asset cannot be bought — 33%
  is a structural maximum, not a fitted value.
- **MOM_N 24 scores 1.0366**, marginally above the chosen 1.0353, but it
  gets there by holding the losing slice-1 RAY trade 30 steps longer
  (−1.8% vs −0.4% net) and holding RAY through a pullback to the window
  end — end-of-window luck, weaker downside discipline, higher drawdown.
  The base MOM_N 12 was kept deliberately.
- Exits (Z_OUT, TRAIL, STOP, MAX_DD) are insensitive on this window: the
  stops/breaker never fired. They are insurance for the unseen final
  window, not fitted levers.

## Determinism

The bot was run twice over the full 864-line practice input; the two
decision logs are byte-identical (`diff` clean). No randomness, no wall
clock, no dict-order dependence (fixed asset order). Runtime ≈ 0.05 s for
the whole window (limit 300 s). Malformed/empty/unknown-asset lines are
answered `hold`; empty input exits 0 with no output.

## Official grader

`grade-local --driver docker` could **not** be run here: this machine has
no Docker and no Python 3.13 (`python3.13` is not on PATH; only 3.12.3),
and installing anything was out of scope. The process driver refuses for
the same reason (it requires `python3.13`). Scores above are from the
independent exact-integer replay described above, which was validated
against the hold baseline (exactly 1.000000) and reproduces the kit
momentum baseline's poor score (0.6209, 440 trades) — consistent with a
churn-heavy strategy. The entry itself is standard-library-only Python
with no 3.12-only or 3.13-only syntax, so it should run unchanged under
the grader's Python 3.13.

## Final-window risks (for the parent agent)

1. **No-trend window.** If 12-11 → 12-14 is flat or down, the bot mostly
   holds BTC and scores ≈ 1.0 (minus any whipsaw). That is the designed
   floor, not a bug — but it cannot win a prize in a trendless window
   against bots that catch small moves.
2. **Choppy whipsaw.** The practice flat slices stayed clean at Z_IN 1.2,
   but a choppier final window could still trigger false entries; the
   3.5% breaker caps the damage, at the cost of possibly liquidating near
   a bottom.
3. **Late-window reversal.** Entries stop at step 276, but a position
   entered at ~270 that reverses in the last steps has little exit room;
   the trailing stop mitigates this only if the reversal is gradual.
4. **Single-direction only.** The bot cannot profit from a downtrend in
   ETH/SOL/RAY vs BTC; it can only sit in BTC.
5. **Practice-window shape.** The practice rally is concentrated in the
   last day; the parameters were validated across three slices, but 288
   candles is one sample — the plateau checks above are the main defence
   against overfitting.
