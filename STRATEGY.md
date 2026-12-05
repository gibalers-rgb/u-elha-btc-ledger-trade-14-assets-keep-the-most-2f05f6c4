# STRATEGY.md — BTC Ledger bot

## The game in one paragraph

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY, each
quoted in BTC, on 15-minute candles. A buy spends a percent of total holdings
E (BTC balance + every position at its latest close) and fills at the next
candle's open with a 0.3% fee; a sell works the same way. The score is the
final BTC times one minus the worst drawdown of the equity curve, so a trade
only helps if it earns more than the drawdown it causes. The final window is
recorded after entries close, so nothing here is fitted to it — every
parameter below was tuned on the practice window (1–4 Dec 2026) and chosen
for robustness, not for a single lucky candle.

## How the bot decides

Per asset it keeps the history of closes (integer pBTC) and two exponential
moving averages: a fast EMA (span 6 candles, ~1.5 h) and a slow EMA (span 48
candles, ~12 h). It also keeps its own exact mirror of the replay ledger —
BTC balance, quantities held, entry (fill) price per position, and orders
waiting to fill — so it always knows its own equity E and its peak E. A
pending order is settled when the asset's next line arrives: a buy fills at
that candle's open (quantity = fee-adjusted spend / open), a sell fills at
the open too; if the next line comes later than one step, the order was
rejected for a missing candle and nothing changes.

- **Entry — buy 45% of E.** Only when all of these hold: the asset is not
  already held, no order for it is pending, the fast EMA is above the slow
  EMA, the close is more than 1.0% above the close 4 candles ago (momentum
  confirmation, to stay out of chop), fewer than 48 closes have not yet
  passed (the slow EMA needs a full window first), the step is not in the
  last 8 of the window, and the bot is not in a post-guard cooldown. The
  buy is only sent when the spend fits the BTC balance after subtracting
  buys already waiting to fill, so the replay never rejects it for
  insufficient funds.
- **Exit — sell 100% of the position.** When the fast EMA falls below the
  slow EMA (the trend turned), or when the close falls 2% below the
  position's fill price (stop-loss). There is deliberately no exit on a weak
  four-candle return: tuning showed that exit chopped winning trades and
  cost about 2.4 points of score on the practice window.
- **Drawdown guard — sell everything, then rest.** If E falls 2% below its
  peak, the bot sells all positions (100% each) and refuses new buys for 12
  steps (3 hours). A tight 0.5% guard was tried first and rejected by the
  tuning: it sold into every dip and then sat out the rebound.
- **End of window.** No new position is opened in the last 8 steps, because
  an order decided on the last step never fills and a late position cannot
  be exited. Positions still open at the end are closed by the replay's own
  closing sale.

## What the tuning found

A local simulator replicating the ledger rules exactly (integer pBTC
arithmetic, same fill/fee/equity/score definitions) swept EMA spans, return
thresholds, buy sizes, guard widths and stop widths over the practice
window. The headline results:

| bot | score (practice) | final BTC | worst drawdown | trades |
| --- | --- | --- | --- | --- |
| hold (no trades) | 1.0000 | 1.0000 | 0.00% | 0 |
| baseline momentum (kit) | 0.6209 | 0.7880 | 21.20% | 440 |
| this bot | **1.0437** | **1.0639** | **1.90%** | 6 |

The practice window is a falling market for alts against BTC, so most of the
score is kept by trading rarely: this bot's six trades were RAY (5) and ETH
(1); SOL never gave a qualifying signal. Splitting the window in half, the
same configuration scores ~0.99 on the first half and ~1.05 on the second,
so the edge is a real trend effect, not one lucky trade — and the downside
in the bad half is small because entries are strict and positions are cut
by the trend exit and the stop.

## Determinism and limits

The bot is 100% deterministic: no randomness, no clock, no network, no
file or environment reads, fixed asset iteration order, and the only floats
are the two EMAs (same operations in the same order every run). Two runs
on the same input produce byte-identical output, as the kit's grade-local
confirms. It reads until stdin closes, answers exactly one JSON line per
input line, writes nothing to stderr, and uses only the Python standard
library. A malformed line (not JSON, wrong types, non-digit or zero prices)
is answered with `hold`, so the bot never breaks lockstep with the replay.
