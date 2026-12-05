# LSR-03 — 15m Change-of-Character Trend Continuation v1

**Status:** screened and retired — `MIXED_NOT_UNIVERSAL` (2026-12-05).
**Relationship:** sibling experiment to LSR-01 and LSR-02. Neither prior version is modified.

## Research question
Can a 15m market-structure change during the existing 1H pullback/retest window produce a more useful continuation entry without requiring a liquidity sweep or reclaim?

## Frozen rules

### 4H regime
Use the LSR-01/02 regime unchanged: completed 4H close above EMA50, EMA50 above EMA200, and EMA50 above its value four completed 4H bars earlier for long; exact mirror for short.

### 1H pullback/retest
Use the existing 1H event unchanged: strict 2L/2R confirmed pivot known before the retest candle opens; wick touches/crosses the level and candle closes back beyond it in the directional candle color. Event remains valid for the next four completed 15m decisions (one hour) and is invalidated when the 4H regime ends.

### 15m CHoCH — no sweep required
Use strict 2-left/2-right confirmed 15m fractal pivots, with the same causal availability rule as LSR-01: a pivot at candle k is confirmed only after candle k+2 closes and can first be used by the candle opening after that confirmation.
- Bullish CHoCH: while a bullish 1H retest event is active and 4H regime remains bullish, a completed 15m candle closes strictly above the latest already-confirmed 15m swing high.
- Bearish CHoCH: while a bearish 1H retest event is active and 4H regime remains bearish, a completed 15m candle closes strictly below the latest already-confirmed 15m swing low.
- No wick sweep, liquidity penetration, reclaim, candle-color, minimum body, close-location, or volume condition is required on the 15m CHoCH candle.
- The first qualifying CHoCH consumes the active 1H retest event. No event reuse. If the 1H event expires or the 4H regime ends first, no CHoCH is emitted.

This is a structural break/character-change trigger, not a sweep-and-reclaim trigger. The close must break the latest confirmed opposing swing; merely touching or wicking through it does not qualify.

### 5m confirmation
Use the LSR-01/02 5m trigger unchanged: during the next three completed 5m decisions after the CHoCH candle closes, close strictly beyond the CHoCH candle high for long or low for short, relative volume >= 1.20 versus the previous 20 completed 5m bars excluding current, and matching live 4H regime. Fill at next 5m open; one trigger per CHoCH.

### Stop, target and execution
Keep the existing simulator contract, with one necessary anchor substitution because no sweep extreme exists: long stop anchor is the low of the 15m CHoCH candle; short stop anchor is its high. Add/subtract 0.25 × 5m ATR(14) measured at the 5m trigger close. The actual next-open fill must be on the valid side of the stop or the setup is consumed and discarded. Fixed 3R target from actual fill. One position per instrument, 1x full-equity notional, no pyramiding/scaling. Intrabar stop/target evaluation; stop first if both touch; adverse stop-gap slippage; target limit fill at target; entry/exit fees and cached funding cashflows. After exit, require a fresh 1H retest and subsequent 15m CHoCH.

## Evaluation
Same frozen protocol as LSR-01/02: BTC, ETH, SOL, BNB, XRP; 2026-03-02 inclusive to 2026-11-27 exclusive; 60 calendar days warm-up; $10,000 initial equity; 100% allocation; 1x leverage; 5bp fee per side; base 2bp slippage per side; stress 5bp slippage per side; cached funding only, coverage reported and missing observations not treated as observed zero.

## Anti-overfitting / decision
One fixed hypothesis. No parameter sweep, no ticker-specific settings, no asset exclusions, no changing pivot width, timeframe, 1H/4H logic, 5m trigger, stop buffer, target, costs or date window after results. Compare all five assets and both cost levels. Preserve all LSR-01/02 results. A larger trade count alone is not success; assess net return, drawdown, PF, stress return, trade count and funding coverage. Historical screening is not forward validation or live-trading approval.

## Implementation
Signal engine: `lsr03.py`. Dedicated baseline runner: `tools/run_lsr03_baseline.py`. Tests: `tests/test_lsr03.py`. Owner-run tests and baseline are pending. Do not trigger CI.

## Baseline outcome — mixed and not universal (2026-12-05)

Owner-run validation: 3 focused tests passed; full test suite passed (467 tests). The five-asset baseline completed successfully (5/5) over the frozen interval and cost protocol. Artifact: `results/lsr03_baseline_20261205T041848Z.csv`.

| Instrument | Base net return | Max drawdown | Stress net return | Trades | Signals | Funding coverage |
|---|---:|---:|---:|---:|---:|---:|
| BTC | +13.57% | -7.55% | +9.61% | 43 | 56 | 34.3% |
| ETH | -25.53% | -26.20% | -26.71% | 36 | 36 | 0.0% |
| SOL | -0.64% | -17.53% | -4.89% | 36 | 41 | 0.0% |
| BNB | -1.14% | -12.34% | -1.85% | 44 | 48 | 0.0% |
| XRP | -18.57% | -18.81% | -19.60% | 38 | 45 | 0.0% |

Mean base return was **-6.46%**, mean stress return **-8.69%**, and mean max drawdown **-16.49%**. The baseline generated 197 trades from 226 signals. Only BTC was profitable at base and stress costs; the aggregate and four other instruments were negative.

**Decision: `MIXED_NOT_UNIVERSAL — RETIRED`.** Do not tune the CHoCH rule, pivot width, timeframes, trigger, stop, target or filters; do not create a BTC-only variant or exclude losing instruments. Preserve the CSV unchanged. Funding is incomplete (BTC 34.28%; all other assets 0%), so these results are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation.