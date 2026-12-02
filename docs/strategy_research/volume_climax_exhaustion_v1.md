# Strategy hypothesis: volume-climax exhaustion reversal v1

## Research intent

Test whether an unusually high-volume, unusually wide 15m candle that closes near its extreme is a short-lived exhaustion event, and whether a one-bar reversal confirmation offers a tradeable counter-move.

This is a volume/price-event hypothesis. It is not a Bollinger/RSI stretch signal, a range-sweep fade, an EMA pullback, or a Donchian breakout. The event is defined by relative volume and true range, and the entry requires a separate confirmation candle.

The same rules and parameters apply to BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. No ticker-specific filters, overrides, or performance-based exclusions.

## Frozen rules

Execution timeframe: 15m. All rolling references use prior completed bars where specified.

Calculate:
- Wilder ATR(96), including the current event candle.
- Current candle true range.
- Current volume divided by the mean volume of the prior 96 bars (the current candle is excluded from the volume average).
- Close location within the current candle: (close - low) / (high - low).

A climax event requires both:
1. Relative volume is at least 3.0.
2. Current true range is at least 2.0 × ATR(96).

Bearish climax candidate (potential long):
1. The climax candle closes in its bottom 20% (close location <= 0.20).
2. The immediately following candle is bullish and closes above the climax candle midpoint.
3. Enter long at the open of the bar after that confirmation candle.

Bullish climax candidate (potential short) is the exact mirror:
1. The climax candle closes in its top 20% (close location >= 0.80).
2. The immediately following candle is bearish and closes below the climax candle midpoint.
3. Enter short at the open of the bar after that confirmation candle.

A candidate expires after the immediately following candle. There is no delayed confirmation or stacking of candidates.

## Frozen exits

At confirmation close, freeze:
- Long stop at the climax candle low.
- Long target at confirmation close + 2 × (confirmation close − climax low).
- Short stop at the climax candle high.
- Short target at confirmation close − 2 × (climax high − confirmation close).

Stop and target decisions are close-based and fill at the next bar open, consistent with the engine's existing signal convention. The 2R target is measured from the confirmation close, not retroactively recalculated from the next-open fill. No EMA exit, trailing stop, time stop, scaling, pyramiding, higher-timeframe gate, or funding-time avoidance is included.

If required volume data is absent, the run must fail explicitly; do not silently substitute zero volume or another field. A zero-range candle cannot qualify.

## Fixed evaluation protocol

- Apply one exact YAML configuration to BTC, ETH, SOL, BNB and XRP.
- Use the clean baseline interval: 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.
- Preserve every instrument and any failure row.
- Base costs: 5 bp fee + 2 bp slippage per side. Stress: total 5 bp fee + 5 bp slippage per side.
- Report funding coverage; missing funding is not evidence of zero funding cost.
- Do not change parameters, dates, universe, or rules after inspecting results.

## Decision rule

Reject if the strategy is broadly negative after base costs, collapses under common stress, or only works on a subset of instruments. A positive screen is not approval: complete funding coverage, a later untouched forward period, and paper validation remain necessary.

## Anti-overfitting contract

The 96-bar volume window, 3.0 relative-volume threshold, 96-bar ATR, 2.0 ATR range threshold, 20% close-location boundary, one-bar confirmation, and 2R target are frozen before the first run. No sweep, ticker-specific adjustment, threshold rescue, date selection, or asset exclusion. A failed result is a valid outcome.
