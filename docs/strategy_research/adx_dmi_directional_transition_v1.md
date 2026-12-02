# ADX/DMI directional-strength transition v1

## Status and purpose

**Status: PENDING_BASELINE.** This is a frozen, ticker-universal research hypothesis, not an approved or profitable strategy. It tests whether the transition from weak to established directional strength, with direction supplied by DMI, contains a tradable continuation signal. It is not an EMA crossover, price-channel breakout, or CHOP/ATR compression-release strategy.

## Market hypothesis

Directional movement measures which side is making greater progress in the current bar. The +DI/-DI pair identifies directional leadership, while ADX measures the strength of that directional movement without specifying direction. A transition from ADX below 20 to ADX at or above 20, with ADX rising and one DI leading, is treated as the first observable bar of an emerging directional regime.

The hypothesis may fail because ADX is lagging, a threshold cross may occur after much of the move, and DI leadership can reverse quickly. Those are outcomes to measure, not reasons to add filters after seeing results.

## Frozen signal contract

- Instrument universe: BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP.
- Signal timeframe: 15m. The engine's required 1H series is retained for schema compatibility; higher-timeframe alignment is disabled.
- DMI/ADX period: 14 bars.
- ADX regime threshold: 20.
- Entry event: previous ADX is strictly below 20; current ADX is at or above 20; current ADX is strictly greater than its prior value; and the current directional indicator is dominant.
- Direction: +DI > -DI enters long; -DI > +DI enters short. Equal DI values produce no entry.
- Holding state: remain long while ADX is at or above 20 and +DI remains strictly greater than -DI; remain short while ADX is at or above 20 and -DI remains strictly greater than +DI.
- Signal exit: ADX falls below 20 or DI leadership ceases to support the open direction.
- Protective exit: shared engine close-based stop at 2.0 × ATR(14), measured from the signal close.
- Execution: signal at completed 15m close, fill at next 15m open. Long/short symmetric, one position at a time, no pyramiding.
- No EMA gate, price-channel breakout, CHOP/volatility gate, volume filter, extra momentum filter, profit target, trailing stop, time stop, funding-time avoidance, scaling, or ticker-specific rule.

## Indicator definitions and warm-up

For each bar, upward movement is high minus prior high and downward movement is prior low minus low.

- +DM is upward movement when it is positive and strictly greater than downward movement; otherwise zero.
- -DM is downward movement when it is positive and strictly greater than upward movement; otherwise zero.
- True range is the maximum of high-low, absolute high minus prior close, and absolute low minus prior close.
- Wilder-smoothed TR, +DM and -DM use alpha = 1/14 and adjust=False, with 14 observations required.
- +DI = 100 × Wilder-smoothed +DM / Wilder-smoothed TR.
- -DI = 100 × Wilder-smoothed -DM / Wilder-smoothed TR.
- DX = 100 × abs(+DI - -DI) / (+DI + -DI). A zero DI sum is undefined.
- ADX is the Wilder-smoothed DX using alpha = 1/14, adjust=False, with 14 defined DX observations required.

The first ADX values therefore require the DMI warm-up plus the ADX smoothing warm-up. Undefined values cannot generate entries. The common baseline's 60 calendar days of warm-up comfortably exceeds this requirement.

## Data and missing-value policy

Only OHLC data is required. Missing, non-finite or invalid OHLC is handled by the engine's existing data validation. Undefined indicator values produce no signal; there is no substitute indicator or synthetic data.

## Fixed evaluation contract

Use the repository's unchanged tools/fresh_baseline.py protocol:
- 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.
- All five instruments, same rules and parameters.
- $10,000 initial equity, 100% allocation, 1x leverage, no forced flat before funding.
- Base costs: 5 bp fee + 2 bp slippage per side.
- Stress costs: 5 bp fee + 5 bp slippage per side.
- Cached funding only where available; report coverage and do not treat missing funding as known zero.
- Preserve prior CSVs and write a new timestamped result artifact. No parameter selection or asset/date exclusions.

The expected next baseline size is 150 rows (30 YAML configurations × five instruments), provided all strategy/asset runs complete. This is a forecast, not a result.

## Predeclared screening decision

- REJECTED_SCREEN: all five assets have non-positive base-cost returns, or the strategy fails broadly under the common cost stress.
- MIXED_NOT_UNIVERSAL: some assets pass but one or more materially fail; do not exclude or tune the losing assets.
- RETAIN_FOR_FURTHER_VALIDATION: only if all five assets are positive at base costs and remain positive under stress, with no extreme drawdown or single-trade dependence. This status still requires complete funding data, an untouched forward period and paper validation.

Do not optimize the ADX period, ADX threshold, DI rules, stop distance, or exit condition after inspecting results. Do not recreate this same ADX threshold-transition hypothesis with cosmetic parameter changes if it fails.
