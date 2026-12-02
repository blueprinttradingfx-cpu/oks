# Choppiness-to-volatility expansion v1

## Status and purpose

**Status: PENDING_BASELINE.** This is a frozen, ticker-universal research hypothesis, not an approved or profitable strategy. It tests whether a transition out of a persistently choppy regime, accompanied by volatility expansion, provides a directional continuation entry. It is deliberately not a price-channel breakout: no recent high/low crossing is used to trigger or direct the trade.

## Market hypothesis

A high Choppiness Index indicates that aggregate true range has been large relative to the net high-low span, consistent with inefficient, two-sided movement. A downward crossing of the conventional 61.8 boundary marks a transition out of that choppy regime. If short-term ATR is simultaneously above its preceding 96-bar average, the transition is accompanied by volatility expansion. The expansion candle's body supplies direction: bullish close above open for long; bearish close below open for short.

This hypothesis may fail because CHOP is lagging, ATR expansion may occur after much of a move, and candle-body direction may be noisy. Those are outcomes to measure, not reasons to add filters after seeing results.

## Frozen signal contract

- Instrument universe: BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP.
- Signal timeframe: 15m. The engine's required 1H series is retained for schema compatibility but higher-timeframe alignment is disabled.
- Choppiness period: 96 bars.
- Choppiness transition threshold: 61.8.
- ATR period: 14 bars.
- ATR expansion reference: arithmetic mean of the prior 96 ATR(14) values; current ATR is excluded from this reference.
- Entry event: previous CHOP is at or above 61.8 and current CHOP is below 61.8; current ATR(14) is strictly above the prior-96-bar mean ATR(14); and the signal candle has a non-zero body.
- Direction: close > open enters long; close < open enters short. No entry if open equals close.
- Holding state: remain in the position while CHOP remains below 61.8.
- Signal exit: close-based CHOP returns to or above 61.8.
- Protective exit: shared engine close-based stop at 2.0 × ATR(14), measured from the signal close; the engine fills decisions at the next bar open.
- Execution: signal at completed 15m close, fill at next 15m open. Long/short symmetric, one position at a time, no pyramiding.
- No volume requirement, EMA/DMI/ADX gate, price-channel breakout, additional momentum filter, target, trailing stop, time stop, funding-time avoidance, scaling, or ticker-specific rule.

## Indicator definitions and warm-up

True range is the maximum of high-low, absolute high minus prior close, and absolute low minus prior close. ATR(14) uses the engine's Wilder-smoothed implementation.

For each bar, Choppiness Index is:

`CHOP(n) = 100 × log10(sum(TR, n) / (highest(high, n) - lowest(low, n))) / log10(n)`

with n = 96. The current bar is included in the CHOP window. A zero or invalid high-low span yields an undefined CHOP value and cannot generate a signal.

The ATR expansion reference is `mean(ATR(14).shift(1), 96)`; it excludes the current ATR observation. A signal is unavailable until all CHOP, ATR and reference values are defined. The common baseline's 60 calendar days of warm-up comfortably exceeds this indicator warm-up.

## Data and missing-value policy

Only OHLC data is required. Missing, non-finite or invalid OHLC is handled by the engine's existing data validation. Undefined indicator values produce no signal; there is no substitute indicator, volume fallback or synthetic data.

## Fixed evaluation contract

Use the repository's unchanged `tools/fresh_baseline.py` protocol:
- 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.
- All five instruments, same rules and parameters.
- $10,000 initial equity, 100% allocation, 1x leverage, no forced flat before funding.
- Base costs: 5 bp fee + 2 bp slippage per side.
- Stress costs: 5 bp fee + 5 bp slippage per side.
- Cached funding only where available; report coverage and do not treat missing funding as known zero.
- Preserve prior CSVs and write a new timestamped result artifact. No parameter selection or asset/date exclusions.

The expected next baseline size is 145 rows (29 YAML configurations × five instruments), provided all strategy/asset runs complete. This is a forecast, not a result.

## Predeclared screening decision

- `REJECTED_SCREEN`: all five assets have non-positive base-cost returns, or the strategy fails broadly under the common cost stress.
- `MIXED_NOT_UNIVERSAL`: some assets pass but one or more materially fail; do not exclude or tune the losing assets.
- `RETAIN_FOR_FURTHER_VALIDATION`: only if all five assets are positive at base costs and remain positive under stress, with no extreme drawdown or single-trade dependence. This status still requires complete funding data, an untouched forward period and paper validation.

Do not optimize the CHOP period/threshold, ATR period/reference, stop distance, or candle-direction rule after inspecting results. Do not recreate this same regime-transition hypothesis with cosmetic threshold or lookback changes if it fails.
