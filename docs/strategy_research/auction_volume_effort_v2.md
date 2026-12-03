# Strategy hypothesis: auction volume effort/result v2 ablations

## Research intent

Auction volume effort/result v2 is a diagnostic redesign of `auction_volume_effort_v1`. It keeps the same OHLCV proxy for effort, result, and Value Area, while testing three independent controls identified in the v1 failure analysis:

1. a prior-only volatility throttle;
2. multi-bar Value Area acceptance and reclaim;
3. POC-exit hysteresis plus post-exit cooldown.

These are signal-state ablations, not a claim that candle volume reconstructs order flow. The current engine keeps fixed 1x equity-fraction sizing so the comparison isolates signal behavior.

## Variants

- `auction_volume_effort_v2_throttle`: blocks new entries when 24-hour realized volatility is at or above its prior rolling 80th-percentile reference, or when the current range is at least 2.5 ATR. Existing v1-style acceptance and exits are otherwise retained.
- `auction_volume_effort_v2_acceptance`: requires three consecutive closes beyond VAH/VAL for acceptance and three-bar holds for reclaims. Absorption/exhaustion logic is otherwise retained.
- `auction_volume_effort_v2_anti_churn`: requires two consecutive POC violations or a 0.25 ATR POC buffer to exit, then blocks new entries for four bars.
- `auction_volume_effort_v2_combined`: activates all three controls.

All references are causal: rolling volatility thresholds are shifted so the current bar does not define its own reference threshold. Signals are decided at the completed close and filled at the next bar open.

## Frozen test controls

The base v1 parameters remain unchanged. v2 controls are fixed at acceptance bars = 3, volatility window = 96 bars, volatility reference window = 2,688 bars, caution percentile = 0.80, shock percentile = 0.95, shock range = 2.5 ATR, POC exit count = 2, POC buffer = 0.25 ATR, and post-exit cooldown = 4 bars.

## Current validation status

The four variants passed the repository test suite and were run on the available BTC-USDT-SWAP 15-minute cache with the same base costs and date interval as v1. The checkout currently contains only BTC execution candles, so a valid five-asset v2 screen cannot be claimed until ETH, SOL, BNB, and XRP 15-minute data are available. No missing-asset results are fabricated.

The comparison artifact is `results/auction_volume_effort_v2_btc_comparison.md`. The BTC run is diagnostic only; even the combined variant remains negative in-sample and requires cross-asset, stress-cost, complete-funding, and untouched-forward validation.
