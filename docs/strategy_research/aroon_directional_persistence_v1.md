# Aroon directional persistence v1 — frozen hypothesis

## Status

**IMPLEMENTED_AWAITING_LOCAL_TESTS** — frozen contract, signal family, YAML configuration and deterministic tests are committed. The repository owner must run local tests before the baseline.

## Market behaviour being tested

Aroon measures the age of rolling price extremes. The hypothesis is that a sustained imbalance between the recency of highs and lows identifies directional persistence, even when the current candle does not make a new extreme.

This is not a Donchian breakout: entry does not require the current high/low to break a prior range, and price does not need to cross a channel. It is also distinct from ADX/DMI: it uses the age of rolling extrema, not smoothed positive/negative directional movement or an ADX strength threshold.

## Frozen indicator definition

- Timeframe: completed 15-minute candles.
- Lookback: 96 bars.
- Window: the current candle and previous 95 completed candles.
- For each window, identify the most recent occurrence of the maximum high and minimum low. If an extreme is tied, use its most recent occurrence.
- Let (b_H) be the number of bars since that most recent maximum high, and (b_L) the number of bars since that most recent minimum low. Current candle has age 0; oldest candle in the window has age 95.
- (AroonUp = 100 \times (95-b_H)/95).
- (AroonDown = 100 \times (95-b_L)/95).
- (AroonOscillator = AroonUp-AroonDown).
- Current bar is included. No future data. Require a complete 96-bar window; otherwise values are undefined and no signal is allowed.
- High and low must be finite, and high must be greater than or equal to low. Invalid input is a data error; no fallback or imputation.

## Entry and exit

- Long entry: Aroon Oscillator crosses from at or below +50 on the prior completed bar to above +50 on the current completed bar.
- Short entry: Aroon Oscillator crosses from at or above -50 on the prior completed bar to below -50 on the current completed bar.
- The signal is formed at the current candle close and filled at the next candle open.
- No entry is permitted until the 96-bar Aroon window and ATR(14) are both ready.
- Long exit: oscillator is at or below 0 on a completed candle.
- Short exit: oscillator is at or above 0 on a completed candle.
- Protective stop: existing shared close-based 2×ATR(14) stop, measured from the signal close and executed under the engine's standard next-bar-open semantics.
- One position at a time; no pyramiding or scaling.

## Explicit exclusions

No price-channel breakout, new-high/new-low requirement, EMA/ADX/DMI/CHOP/RSI/CMF confirmation, volume filter, higher-timeframe alignment, target, trailing stop, time exit, funding avoidance, re-entry rule, ticker-specific rule, parameter sweep, asset exclusion or post-result adjustment.

## Universe and evaluation protocol

Use the common fresh-baseline protocol without changing strategy parameters:
- BTC, ETH, SOL, BNB and XRP, with identical rules.
- Evaluation interval: 2026-03-02 inclusive to 2026-11-27 exclusive.
- 60 calendar days of unscored warm-up.
- $10,000 initial equity, 100% allocation, 1× leverage, no margin proxy, no forced flat before funding.
- Cached funding where available; missing funding remains a reported limitation, not proof of zero funding cost.
- Base costs: 5 bp fee + 2 bp slippage per side.
- Stress costs: 5 bp fee + 5 bp slippage per side.
- Preserve the resulting CSV unchanged.

## Decision rule

- **REJECTED_SCREEN** if all five instruments are non-positive at base costs, or if the common stress results show broad failure. Retire this exact oscillator threshold-cross / zero-line exit hypothesis; do not tune it.
- **MIXED_NOT_UNIVERSAL** if results are positive on some instruments but materially negative on others or fail the common stress.
- **RETAIN_FOR_FURTHER_VALIDATION** only if all five instruments are positive at base and stress costs with controlled drawdown. This is not approval; full funding data, a later untouched forward interval and paper validation are still required.

## Anti-overfitting contract

The 96-bar period, ±50 entry thresholds, zero-line exits, ATR(14) and 2×ATR stop are fixed. Do not sweep or alter them after seeing results. Do not add filters, exclude an instrument, select dates, or create cosmetic variants to rescue a weak result. If implementation tests expose a genuine formula or execution defect, correct the defect transparently before running the baseline and retain the audit trail.


## Implementation record

- Signal function: `aroon_oscillator` in `signals.py`; rolling extrema ties resolve to the most recent occurrence.
- Signal family: `aroon_directional_persistence`.
- Strategy config: `strategies/aroon_directional_persistence_v1.yaml`.
- Regression tests: indicator age/tie arithmetic, invalid OHLC inputs, threshold entry/zero-line exit, warm-up gating and config validation.
- No baseline has been run. The implementation review did not execute pytest and did not trigger CI.
