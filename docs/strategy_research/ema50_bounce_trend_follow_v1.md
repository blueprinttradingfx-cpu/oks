# Strategy hypothesis: EMA50 bounce trend-follow v1

## Research intent

Test whether a close-confirmed rejection of the 15m EMA(50), taken only in the direction of a separately confirmed 1H EMA(50) trend, can capture continuation after a pullback without chasing momentum or using the previously rejected EMA50/RSI/MACD confirmation family.

This is a new hypothesis, not a modification or rescue of the rejected MTF EMA50/RSI/MACD family. It also differs from the previously rejected trend-pullback continuation v1: that strategy used a 1H EMA(50)/EMA(200) regime, a 15m EMA(20)/EMA(50) alignment, and an EMA(20) reclaim. This strategy uses a single EMA(50) on both timeframes and a price-touch/rejection event at the execution-timeframe EMA(50).

The strategy is universal: identical rules and parameters for every instrument. No ticker-specific filters, overrides, or activity-based exclusions.

## Frozen rules

- Regime timeframe: 1H.
- Signal/execution timeframe: 15m.
- Indicator: close-based EMA(50) on each timeframe; ATR(14) on 15m for the common protective stop.
- All candles must be completed. The 1H regime value is aligned causally and becomes available only after the 1H candle closes.

### Long entry

1. Latest completed 1H close is above its 1H EMA(50).
2. 1H EMA(50) is rising: current completed 1H EMA(50) is greater than its value four completed 1H bars earlier.
3. The completed 15m candle has a low at or below its 15m EMA(50), and closes above that EMA(50).
4. The same 15m candle is bullish (close > open).
5. Enter long at the next 15m bar open.

### Short entry

Exact mirror:
1. Latest completed 1H close is below its 1H EMA(50).
2. 1H EMA(50) is falling: current completed 1H EMA(50) is less than its value four completed 1H bars earlier.
3. The completed 15m candle has a high at or above its 15m EMA(50), and closes below that EMA(50).
4. The same 15m candle is bearish (close < open).
5. Enter short at the next 15m bar open.

No RSI, MACD, ADX, volume, CCI, ATR-activity filter, EMA crossover, EMA20 reclaim, or discretionary candle pattern is used for entry.

## Exit and risk contract

- Protective stop: fixed 2.0 × 15m ATR(14), referenced to the signal candle close and ATR at signal time under the existing shared-engine exit convention. It is close-evaluated and fills at the next bar open; it is not an intrabar or actual-fill-anchored stop.
- Long signal exit: a completed 15m close below its EMA(50), or the latest completed 1H close is at/below its EMA(50).
- Short signal exit: a completed 15m close above its EMA(50), or the latest completed 1H close is at/above its EMA(50).
- Signal exits fill at the next 15m open under the shared engine convention.
- Stop execution uses the shared engine's documented close-evaluated, next-open convention. No intrabar stop fills are modeled.
- One position at a time; no pyramiding, scaling, same-candle reversal, time stop, trailing stop, profit target, or giveback exit.
- No same-direction re-entry until a new, distinct EMA50 touch-and-rejection candle occurs after the previous position has exited.

## Fixed evaluation protocol

- Apply exactly the same rules and parameters to all available instruments.
- Universe: BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP, provided each instrument's required 15m and 1H caches pass the same integrity gate. ETH's missing 5m cache is irrelevant to this 15m/1H strategy. If its 15m/1H caches are unavailable or fail integrity, report that data failure explicitly; never omit it because of performance.
- Evaluation interval: 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.
- Initial equity: $10,000; equity fraction 100%; leverage 1x; margin model none; no forced flat before funding.
- Base costs: 5 bp fee + 2 bp slippage per side.
- Stress costs: 5 bp fee + 5 bp slippage per side.
- Funding: use cached funding when available; do not silently impute missing funding as zero. Report funding cashflows and actual coverage per instrument. Incomplete coverage must be prominently labelled.
- Report base and stress return, marked-to-market maximum drawdown, Sharpe, Sortino, trades, win rate, profit factor, exposure, fees, funding, funding coverage, and monthly returns.
- Preserve all per-instrument rows and failed runs.

## Decision rule

Reject the hypothesis if it is broadly negative after base costs, collapses under stress costs, or depends on a single instrument. A single positive instrument is not evidence of a universal edge. A result that survives this screen still requires funding-complete data, an untouched forward period and paper-trading validation.

## Anti-overfitting contract

- No parameter sweeps, optimization, genetic/Bayesian search, or per-instrument calibration.
- Do not change EMA length, slope lookback, timeframe, touch condition, candle-color confirmation, stop multiple, exits, dates, or universe after viewing results.
- Do not add filters or asset-specific exceptions to rescue weak performance.
- Preserve the complete result artifact unchanged. A negative result is a valid outcome.


## Frozen v1 result — rejected

Result artifact: `results/fresh_baseline_20261204T214525Z.csv` (commit `e483bf58`). All five required instruments completed successfully (`status=ok`) on the frozen evaluation window; no asset was omitted.

| Instrument | Base return | Max drawdown | Stress return | Trades | Profit factor |
|---|---:|---:|---:|---:|---:|
| BTC | -73.46% | -75.23% | -84.98% | 947 | 0.507 |
| ETH | -72.59% | -75.27% | -84.44% | 942 | 0.573 |
| SOL | -76.63% | -78.52% | -87.06% | 983 | 0.590 |
| BNB | -76.85% | -78.87% | -87.19% | 985 | 0.473 |
| XRP | -80.31% | -81.09% | -89.15% | 990 | 0.486 |

Across the five instruments, mean base return was **-75.97%**, mean maximum drawdown **-77.80%**, mean stress return **-86.56%**, and mean profit factor **0.526**. The run generated 4,847 trades in total (969 average per instrument). No instrument was profitable and only ETH recorded one positive month; the other four recorded zero.

**Decision: REJECTED — NOT UNIVERSAL.** The hypothesis failed decisively on every instrument before stress costs and deteriorated further under stress. Do not optimize, add filters, or create ticker-specific exceptions. Preserve this result as a completed negative experiment.

Funding caveat: BTC funding coverage was 34.28%; ETH, SOL, BNB and XRP were 0%. The report used cached funding where available and did not impute missing settlements. Funding incompleteness limits precision, but does not change the rejection: all five base returns are deeply negative and all five stress returns are worse.

The backtest is a historical simulation, not evidence of live execution performance.
