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

The four variants were included in the five-asset fresh baseline artifact `results/fresh_baseline_20261203T213658Z.csv` (40 configurations × five instruments; all 200 rows status=ok). This supersedes the earlier BTC-only diagnostic status.

| Variant | Mean base return | Mean stress return | Mean max DD | Mean PF | Total trades |
|---|---:|---:|---:|---:|---:|
| acceptance | -44.50% | -62.24% | -53.93% | 0.781 | 3,234 |
| anti-churn | -37.95% | -56.69% | -47.35% | 0.817 | 3,008 |
| combined | -24.57% | -41.70% | -39.60% | 0.860 | 2,156 |
| throttle | -61.09% | -75.76% | -63.77% | 0.673 | 3,958 |

The combined variant was least poor but remained negative on BTC, ETH, SOL and BNB; XRP alone was +1.90% at base costs and negative under stress. None of the variants establishes a universal edge. The results suggest the controls reduced churn and losses relative to v1 in some configurations, but they do not justify more parameter tuning or ticker-specific rescue. Treat all four as failed diagnostic ablations under the universal screen. Preserve the baseline artifact unchanged.

Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%). No untouched forward validation has been completed. The owner reported four targeted Bollinger tests passed; this does not establish a full-suite pass for the repository. This review did not execute pytest or trigger CI.
