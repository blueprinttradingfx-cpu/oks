# Auction effort-result acceptance v1

## Hypothesis

When price leaves a recently established auction value area and remains accepted outside it, a bar with both elevated volume effort and meaningful directional result may indicate continuation by the active side. This tests the combined volume/price/market-structure idea from the supplied model using an OHLCV proxy. It is not a claim to observe true aggressive orders, passive absorption, or a footprint profile.

## Data and timeframe

The strategy uses confirmed 15-minute OHLCV candles for BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. The same parameters and long/short rules apply to every instrument. Required columns are `open`, `high`, `low`, `close`, and `vol_contracts`; missing volume raises `DataError`.

## Frozen parameters

- Profile window: 96 completed bars.
- Profile bins: 24 equal-width price bins between the prior window low and high.
- Value area: 70% of prior-window volume, grown outward from the highest-volume bin by the larger adjacent bin at each step.
- Acceptance: two consecutive closes above VAH for a long or below VAL for a short; the entry is only on the first bar completing the sequence.
- Effort: current contract volume divided by the mean volume of the prior 96 bars, at least 1.50.
- Result: bullish/bearish candle body is at least 0.50 ATR(14), with direction matching the accepted break.
- Protective exit: shared close-based 2×ATR(14) stop.

The profile uses each prior candle's typical price `(high + low + close) / 3` as its bin observation, weighted by aggregate contract volume. The current candle is excluded from its own profile and volume baseline.

## Entry and exit

A long target is created only when the current close completes two consecutive closes above the current causal VAH, current effort is at least 1.50, the candle closes above its open, and its body is at least 0.50 ATR. A short is the exact inverse below VAL. A long exits when close returns to or below VAH (or VAH is undefined); a short exits when close returns to or above VAL (or VAL is undefined). Higher-timeframe gates, if enabled by the engine, remain shared infrastructure; this configuration disables alignment.

Signals are decided at bar close and filled at the next bar open. The signal layer does not model POC rejection entries because aggregate OHLCV cannot distinguish a POC rejection from an ordinary intrabar touch without a footprint or tick profile.

## Warm-up and validation

The profile, volume baseline, and ATR require their fixed lookbacks. The common runner supplies 60 calendar days of warm-up and scores 2026-03-02 through 2026-11-27 exclusive. Base costs are 5 bp fee plus 2 bp slippage per side; stress is 5 bp fee plus 5 bp slippage per side. Funding coverage is reported and remains incomplete for most assets.

## Decision contract

This candidate is `PENDING_BASELINE` until the owner runs focused tests, the full engine suite, and the clean five-asset baseline. If no instrument is positive at base cost, the exact hypothesis is rejected. If it is positive on some but not all instruments or fails stress, it is mixed rather than universal. No ticker-specific tuning, parameter sweep, profile redesign, asset exclusion, or post-result filter is allowed under v1.

## Limitations

The implementation uses aggregate OHLCV, not bid/ask volume, delta, order-book depth, or exchange-provided volume-profile bins. “Effort” is a relative volume proxy and “result” is candle body normalized by ATR. A positive screen would still require an untouched forward interval, complete funding data, and realistic execution validation before any trading use.
