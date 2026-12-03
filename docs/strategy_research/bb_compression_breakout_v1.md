# Bollinger compression breakout v1 — frozen hypothesis

Status: **IMPLEMENTED — AWAITING LOCAL TESTS**.

## Hypothesis

A volatility contraction may precede directional expansion. This test asks whether a close-confirmed escape from Bollinger Bands, following a recent unusually narrow-band state, produces a repeatable directional move across the same five liquid OKX perpetual swaps.

This is not a Donchian price-channel breakout: the boundary is a rolling standard-deviation envelope, and a recent low-width volatility state is mandatory.

## Frozen data and formula

- Timeframe: completed 15-minute candles.
- Bollinger basis: 20-bar simple moving average of close.
- Bands: basis ± 2 population standard deviations (`ddof=0`), including the current completed candle.
- Band width: (`upper - lower`) / basis; basis must be positive.
- Compression threshold: the 10th percentile of the preceding 96 valid band-width observations, excluding the current bar. Use the rolling quantile's linear interpolation.
- A bar is compressed when its width is less than or equal to that prior-only threshold.
- A breakout is eligible only when at least one compression bar occurred among the preceding 12 completed bars. The current bar cannot qualify itself as the prior compression event.
- All indicator values must be available; otherwise no signal.

## Entries and exits

- Long: current completed close crosses from at/below the previous upper band to above the current upper band, and a compression bar occurred within the preceding 12 bars.
- Short: current completed close crosses from at/above the previous lower band to below the current lower band, and a compression bar occurred within the preceding 12 bars.
- Signal at candle close; enter at next candle open under the shared engine.
- Long exit: completed close returns to or below the current upper band.
- Short exit: completed close returns to or above the current lower band.
- Shared protective stop: close-based 2 × ATR(14), measured from the signal close and filled at the next bar open.
- One position at a time; no pyramiding or scaling.

## Exclusions and data handling

No EMA, ADX/DMI, RSI, CHOP, CMF, VWAP, EOM, Aroon, volume, higher-timeframe confirmation, price-channel breakout, targets, trailing stops, time exits, funding avoidance, ticker-specific rules, parameter sweeps or asset exclusions. Higher-timeframe alignment remains disabled in the YAML.

The strategy uses finite OHLC close data already required by the engine; no volume field is required. Invalid/missing indicator windows remain undefined and produce no signal. The baseline runner's common data validation and execution rules remain authoritative.

## Evaluation contract

- Identical strategy rules and parameters on BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP.
- Same fresh-baseline interval, warm-up, equity, leverage, execution, base costs and stress costs as all other current candidates.
- Funding coverage must be reported; current coverage is incomplete, so results are not fully funding-adjusted.
- Expected baseline size: 175 rows (35 strategy YAMLs × five instruments), assuming every strategy/asset run completes.
- Reject if all five base-cost returns are non-positive or if the broad stress result is negative. A mixed cross-asset outcome remains **MIXED_NOT_UNIVERSAL**.
- A positive screen is not approval: funding completeness, an untouched forward interval and paper validation remain required.

## Anti-overfitting decision

The exact 20/2 Bollinger, prior 96-bar 10th-percentile width, 12-bar compression recency, band-cross entry, band-reentry exit and 2 × ATR(14) stop are frozen. Do not change the window, standard deviation multiplier, quantile, lookback, recency, entry, exit or stop after inspecting results. Do not add filters, exclude instruments or create cosmetic variants. Preserve the baseline artifact unchanged.

Implementation is registered as `bb_compression_breakout` in `signals.py` and `strategies/bb_compression_breakout_v1.yaml`. Deterministic tests have been added to `tests/test_engine.py`. This editing session did not execute pytest or a backtest and did not trigger CI; the owner must run tests locally before the fresh baseline.
