# BTC Ledger bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/YTXOXTY/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/YTXOXTY/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A volatility-normalised multi-asset trend-following bot for [make.fun's BTC Ledger bounty](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4): trade ETH, SOL and RAY against BTC on 15-minute candles, starting from 1 BTC of paper money. Score is final BTC × (1 − worst drawdown), so the bot protects the downside as hard as it chases the upside.

**Strategy:** per asset, a trend z-score (fast−slow log-price EMA, divided by the asset's own realised volatility) must clear 1.2 with positive momentum before buying 33% of holdings; it sells everything on trend reversal, a sharp momentum turn, a 3% stop-loss or a 3.5% trailing take-profit. A portfolio-level 3.5% drawdown breaker liquidates everything and halts new buys. All money math is exact integer pBTC arithmetic; the bot is fully deterministic and runs the 864-line practice window in ~0.05 s. See [STRATEGY.md](STRATEGY.md) and [BACKTEST.md](BACKTEST.md).

**Practice score: 1.035349** (final 1.054661 BTC, max drawdown 1.83%, 6 trades) — above the hold baseline of 1.0000 and the kit's momentum baseline of 0.6209.

Run: `python3 main.py` (Python 3.13, standard library only; reads one JSON candle per line on stdin, writes one JSON decision per line on stdout).
