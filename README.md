# BTC Ledger bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/gibalers-rgb/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/gibalers-rgb/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A drawdown-aware EMA trend-following bot for the make.fun bounty
**"BTC Ledger: Trade 14 Assets, Keep the Most BTC"**. It starts with 1 BTC
of paper money and trades ETH, SOL and RAY quoted in BTC on 15-minute
candles, aiming to finish with the most BTC while keeping its worst
drawdown shallow — the score is final BTC × (1 − worst drawdown).

## How it works

- **Entry:** buy 45% of total holdings when the fast EMA (span 6, ~1.5 h)
  is above the slow EMA (span 48, ~12 h) **and** the close is more than
  1.0% above the close 4 candles ago.
- **Exit:** sell 100% when the fast EMA falls below the slow EMA, or when
  the price falls 2% below the position's fill price.
- **Drawdown guard:** the bot mirrors the replay ledger exactly (balance,
  positions, pending fills) to track its own equity and peak. If equity
  drops 2% below its peak, it sells everything and pauses new buys for
  12 steps (3 hours).
- **End of window:** no new positions in the last 8 steps.

See [STRATEGY.md](STRATEGY.md) for the full reasoning and the tuning
results. Practice-window grade-local: **score 1.0437 BTC, final 1.0639 BTC,
worst drawdown 1.90%, 6 trades** (baseline momentum: 0.6209; hold: 1.0000).

## Run it

Python 3.13, standard library only, no network:

```sh
python3 main.py < candles.ndjson
```

It reads one JSON candle per line on stdin and writes exactly one JSON
decision per line on stdout (`{"action":"hold"}` or
`{"action":"buy","pct":45}` / `{"action":"sell","pct":100}`), then exits
when stdin closes. Fully deterministic — two runs on the same input give
byte-identical output.

## License

MIT — see [LICENSE](LICENSE).

---

Built for [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).
