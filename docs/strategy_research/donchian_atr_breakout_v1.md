# Strategy hypothesis: Donchian channel breakout with ATR risk v1

## Research intent

Test a plain, close-confirmed rolling-range breakout with a fixed ATR protective stop. The hypothesis is that sustained expansion beyond a prior 24-hour price range can capture directional continuation, while the ATR stop limits adverse movement. This version deliberately removes the higher-timeframe EMA direction gate and volume confirmation used by older generic Donchian configurations.

This is **not** a claim that Donchian breakouts are untested. The repository already contains generic Donchian family configurations. In the 2026-12-04 baseline, the 20/10 and 48/24 variants were broadly negative; the 192/96 volume-confirmed variant and 96/48 EMA-gated variant were mixed and not universal. The new experiment is narrowly defined as the 96/48 channel with no EMA alignment filter and a fixed 2×ATR(14) stop. It is not a parameter sweep or a re-run of those older configurations.

## Frozen rules

- Signal/execution timeframe: 15m.
- Reference higher timeframe in the shared config: 1H. **No higher-timeframe directional filter is used**; alignment is explicitly disabled.
- Entry channel: highest high / lowest low of the previous 96 completed 15m bars (24 hours), excluding the current signal candle.
- Long entry: completed 15m close strictly above the prior 96-bar upper channel.
- Short entry: completed 15m close strictly below the prior 96-bar lower channel.
- Entries execute at the next 15m bar open.
- No volume confirmation, EMA/RSI/MACD/ADX/CCI/CMF/VWAP filter, candle-colour condition, or discretionary confirmation.

## Exit and risk contract

- Channel exit: long exits when a completed 15m close is strictly below the lower boundary of the previous 48 completed 15m bars; short exits when a completed 15m close is strictly above the upper boundary of the previous 48 completed 15m bars. The current bar is excluded from both exit-channel calculations.
- Protective stop: fixed 2.0 × 15m ATR(14), using the shared engine convention: anchored to the signal/entry-decision candle close and ATR at that time, evaluated on completed closes and filled at the next bar open. This is not an intrabar stop and is not anchored to the actual next-open fill.
- The channel exit and ATR stop are both active. The shared exit layer blocks same-direction re-entry after a stop until the raw channel signal changes.
- One position at a time; no pyramiding, scaling, same-candle reversal, time stop, trailing stop, profit target, or giveback exit.
- Long and short rules are exact mirrors.

## Fixed evaluation protocol

- Apply the exact same rules and parameters to BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. Require each instrument's 15m and 1H caches to pass the same integrity checks. If a required cache is unavailable or invalid, retain an explicit data-failure row; do not omit an instrument because of performance.
- Evaluation interval: 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.
- Initial equity: $10,000; equity fraction 100%; leverage 1x; margin model none; no forced flat before funding.
- Base costs: 5 bp fee + 2 bp slippage per side.
- Stress costs: 5 bp fee + 5 bp slippage per side.
- Funding: cached funding when available; do not silently impute missing funding as zero. Report funding coverage and clearly flag incomplete coverage.
- Preserve every per-instrument result and failed run.

## Decision rule

Reject the hypothesis if it is broadly negative after base costs, collapses under stress costs, or depends on one instrument. Any mixed outcome is not a universal edge and does not authorize ticker-specific variants.

## Anti-overfitting contract

- No parameter sweeps, optimization, genetic/Bayesian search, or per-instrument calibration.
- Do not change the 96/48 lookbacks, 15m timeframe, ATR period, 2.0 stop multiple, channel definitions, costs, dates, or universe after inspecting results.
- Do not add EMA, volume, or other filters to rescue weak performance.
- Preserve the result artifact unchanged. A negative result is a valid outcome.

## Screen result — 2026-12-04

Artifact: `results/fresh_baseline_20261204T222300Z.csv`. All five instrument runs completed with `status=ok` and no reported execution errors.

| Instrument | Base return | Max drawdown | Stress return | Trades | Profit factor |
|---|---:|---:|---:|---:|---:|
| BTC | -11.55% | -31.02% | -20.66% | 181 | 0.886 |
| ETH | +5.88% | -22.79% | -4.28% | 168 | 1.044 |
| SOL | -33.15% | -40.09% | -40.12% | 183 | 0.736 |
| BNB | -16.62% | -30.37% | -25.75% | 193 | 0.832 |
| XRP | -50.14% | -52.46% | -55.29% | 181 | 0.545 |

Mean base return was -21.11%, mean stress return -29.22%, mean maximum drawdown -35.35%, and mean profit factor 0.809. Total trades: 906. Only ETH was positive at base costs, and ETH turned negative under stress costs; no instrument was positive under stress.

Funding coverage was 34.28% for BTC and 0% for ETH, SOL, BNB and XRP. Funding cashflows were not imputed where data was missing, so these results are not funding-complete and may be optimistic. This caveat does not change the rejection: returns were broadly negative before stress and all five were negative under stress.

**Decision: REJECTED — NOT UNIVERSAL.** Preserve the CSV unchanged. Do not tune the channel lengths, stop multiple, add filters, or create ticker-specific variants.
