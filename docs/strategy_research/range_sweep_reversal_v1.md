# Strategy hypothesis: failed range-break reversal v1

## Research intent

Test whether a brief extension beyond a well-defined recent range that closes back inside the range tends to reverse toward the range midpoint. This is an OHLC-only proxy for a rejected range extension; it does not observe order-book liquidity, hidden orders or actual stop clusters.

This hypothesis is materially different from:
- Donchian breakout, which enters in the direction of a close beyond a prior extreme.
- EMA trend and trend pullback, which follow directional trend states.
- Bollinger/RSI mean reversion, which uses volatility bands and an oscillator to identify stretched closes.

One fixed rule set applies to BTC, ETH, SOL, BNB and XRP. No ticker-specific conditions or performance-based exclusions.

## Frozen rules

Execution timeframe: 15m. Lookback: 96 completed prior bars (24 hours).

Calculate the prior range high and low using the 96 bars before the current signal bar; exclude the current bar. The midpoint is the arithmetic mean of those two levels.

Long entry:
1. Current candle low is strictly below the prior range low.
2. Current candle closes back above the prior range low.
3. Current candle closes below the prior range midpoint (the near-boundary half).
4. Enter long at the next 15m bar open.

Short entry is the exact mirror:
1. Current candle high is strictly above the prior range high.
2. Current candle closes back below the prior range high.
3. Current candle closes above the prior range midpoint.
4. Enter short at the next 15m bar open.

If one candle sweeps both prior range extremes, ignore it as ambiguous. No higher-timeframe direction gate is used.

## Frozen exits

Levels are captured from the signal candle and do not move during the trade:
- Long stop: signal candle low. Long target: prior range midpoint.
- Short stop: signal candle high. Short target: prior range midpoint.
- A stop or target is triggered only by a bar close at/beyond its level; exit fills at the next bar open.

This is deliberately close-based to match the engine's existing signal/next-open execution convention. It is not an intrabar stop simulation; gaps and intrabar touches can therefore differ from live execution. No trailing stop, time stop, scaling, pyramiding, volume/volatility filter, oscillator, funding-time avoidance or parameter optimization is included.

## Fixed evaluation protocol

- Apply the exact same YAML to BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP.
- Use the clean baseline interval: 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.
- Keep all instruments and failures in the artifact. Do not substitute assets or select dates after seeing performance.
- Base costs: 5 bp fee + 2 bp slippage per side. Stress: total 5 bp fee + 5 bp slippage per side.
- Funding coverage must be reported; missing funding is not evidence of zero funding cost.
- Preserve every prior CSV unchanged. With 27 strategy YAMLs, expect 135 rows if all five instruments complete.

## Decision rule

Reject if the strategy is broadly negative after base costs, collapses under common stress, or only appears viable on a subset of instruments. Do not optimize or rescue it with different lookbacks, extra filters, per-ticker settings or cherry-picked periods. A surviving screen still requires complete funding data, a later untouched forward period and paper validation.

## Anti-overfitting contract

The 96-bar lookback, entry location, stop and midpoint target are frozen before the first run. Any future proposal must be a materially different hypothesis, not a parameterized rescue of this one. A weak result is a valid outcome.
