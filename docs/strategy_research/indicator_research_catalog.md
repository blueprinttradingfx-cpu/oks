# Indicator research catalog

## Purpose

Expand strategy research beyond the indicator families already tested, while preventing cosmetic re-creations of failed hypotheses. This catalog is an idea-screening document, not a claim that any indicator has predictive value. No strategy in this document is approved or baseline-pending until its exact rules, data requirements, and decision contract are separately frozen.

All eventual candidates must use identical rules and parameters on BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. No ticker-specific overrides, parameter sweeps, asset exclusions, date selection or result-driven tuning.

## Existing research to avoid duplicating

The registry already records research on:
- EMA crossover/alignment trend systems.
- Donchian channel breakouts.
- Bollinger deviation + RSI extreme mean reversion.
- Return-threshold and volume momentum.
- ATR stop/trailing overlays and profit-lock/giveback overlays.
- Trend pullback continuation.
- Failed prior-range sweep reversal.
- Volume-climax exhaustion reversal.

A new indicator name does not make an old hypothesis new. Stochastic, Williams %R or CCI oversold/overbought entries with a mean target would substantially duplicate the RSI mean-reversion family. A Keltner or Aroon channel breakout that simply replaces Donchian boundaries would be a breakout variant, not a distinct hypothesis.

## Candidate indicator families

| Indicator | Core measurement | Distinct behaviour worth testing | Main duplication / failure risk |
|---|---|---|---|
| ADX + DMI | Trend strength and positive/negative directional movement | A directional regime transition: DI dominance becomes persistent as ADX rises from a weak-trend state | Can collapse into another trend-following crossover; avoid EMA confirmation and generic channel breakouts |
| Choppiness Index | Directional efficiency versus aggregate true range | Transition from congestion to directional movement, with the state transition itself defined before entry | A generic low-choppiness breakout is still a breakout unless the compression state and release are central |
| Keltner width / ATR compression | ATR-normalized channel width | Volatility contraction followed by expansion, testing expansion timing rather than a simple price-band breakout | Avoid merely swapping Bollinger bands for Keltner bands |
| Aroon | Time elapsed since rolling high/low | Change in directional persistence / leadership, rather than price crossing a channel | Can become a Donchian breakout proxy if entry requires a new high/low |
| Chaikin Money Flow (CMF) | Close location weighted by volume | Persistent accumulation/distribution pressure and whether it leads or diverges from price | Related to volume momentum; avoid adding it as a decorative filter to an existing strategy |
| Money Flow Index (MFI) | RSI-like oscillator incorporating volume | Volume-weighted momentum failure or pressure shift | Overbought/oversold reversal is too close to the rejected RSI mean-reversion family |
| Rate of Change (ROC) | Percentage price velocity | Acceleration/deceleration or momentum regime transition | Simple threshold momentum is already weak; a different state hypothesis is required |
| VWAP deviation / reclaim | Price relative to volume-weighted average price | Acceptance/rejection around a session VWAP or a defined rolling VWAP | Mean-reversion-to-average overlaps old mean reversion; session boundaries and timezone handling need explicit specification |
| Ease of Movement (EOM) | Price movement relative to volume | Whether price advances with little volume resistance or stalls despite volume | Volume data quality and scaling across instruments |
| Ulcer Index | Depth and persistence of downside drawdowns | Volatility/risk regime transitions, potentially as a position-state filter | Risk overlay alone may not create an independent entry edge |

## Recommended research order

1. **Choppiness-to-expansion** — a regime-transition hypothesis, not another entry from a new-high/low channel. Define compression using a frozen Choppiness Index state and release using a separate volatility-expansion condition. Avoid EMA/RSI/Donchian gates.
2. ~~ADX/DMI directional transition~~ — **REJECTED_SCREEN (2026-12-03)**. All five instruments lost heavily; do not tune or recreate this threshold-cross / DI-leadership hypothesis.
3. ~~CMF pressure persistence~~ — **MIXED_NOT_UNIVERSAL (2026-12-03)**. The frozen five-asset screen failed to demonstrate a universal edge; do not tune or cosmetically recreate the same pressure-persistence hypothesis.
4. ~~VWAP acceptance/rejection~~ — **REJECTED_SCREEN**. The frozen UTC-day acceptance hypothesis lost heavily on all five instruments; do not create cosmetic VWAP variants.
5. ~~Normalized Ease of Movement (EOM) continuation~~ — **REJECTED_SCREEN**. The exact normalized movement-per-quote-turnover hypothesis lost approximately 100% on all five assets and generated 37,267 trades. Do not tune or create cosmetic variants of this rule.

Keltner width is a useful alternative measurement for candidate 1, but should not be run as a parallel parameterized clone. Aroon, MFI, ROC, EOM and Ulcer Index remain exploratory until a distinct, falsifiable rule is articulated.

## Required contract before implementation

For each selected candidate, write a separate hypothesis document before coding:
- Economic/market behaviour being tested.
- Exact indicator formula and warm-up requirements.
- Frozen timeframe, parameters, entry, exit and execution timing.
- Required columns and explicit missing-data behaviour.
- Identical five-instrument universe and fixed baseline interval.
- Base and stress costs, funding coverage reporting.
- A rejection rule and explicit anti-overfitting constraints.

Only then implement one candidate at a time, add deterministic regression tests, and run the same full baseline. A positive historical screen is not approval: require funding completeness, a later untouched forward interval and paper validation. Preserve every artifact unchanged.


## Candidate status update (2026-12-02)

The first priority candidate, Choppiness-to-volatility expansion, has completed its five-asset screen and is **REJECTED_SCREEN**. The exact hypothesis is retired from tuning and cosmetic variants. The next indicator hypothesis, ADX/DMI directional-strength transition, has now been frozen and registered as PENDING_BASELINE in docs/strategy_research/adx_dmi_directional_transition_v1.md. Its implementation and regression tests are committed; it awaits the same fixed five-asset baseline.


## Candidate status update (2026-12-03)

ADX/DMI directional-strength transition v1 completed its frozen five-asset screen and is **REJECTED_SCREEN**. The pushed artifact is `results/fresh_baseline_20261202T212043Z.csv` (150 rows, all status=ok). Mean base return was -46.35%, mean stress return -59.01%; all five instruments were negative in both cases. The exact ADX(14) crossing / DI-leadership hypothesis is retired from tuning and cosmetic variants. CMF pressure persistence is now the next candidate for a separately frozen hypothesis contract.


## Candidate status update (2026-12-03)

CMF pressure persistence v1 is frozen, implemented and registered as `PENDING_BASELINE`. It uses rolling CMF(96), three-bar persistence beyond ±0.10 and a ±0.05 release band. The next full baseline is expected to contain 155 rows (31 strategies × five assets). This is a forecast only; local tests and the baseline remain to be run by the repository owner. Do not tune the frozen contract after results.


## CMF pressure persistence screen result (2026-12-03)

The fixed baseline produced BTC +7.98% base / +0.72% stress; ETH -16.00% / -20.34%; SOL -1.88% / -7.16%; BNB -1.87% / -9.23%; XRP +0.58% / -5.45%. Mean drawdown was -21.95%. Funding coverage was 34.28% for BTC and 0% for the other four instruments. The result is not funding-complete or forward-validated. Do not adjust CMF period, thresholds, persistence or release levels to rescue it.


## VWAP data audit and hypothesis freeze (2026-12-03)

The owner confirmed that `python tools/audit_vwap_data.py` passed for all five 15-minute caches: zero duplicate timestamps, misaligned timestamps, gaps or zero-volume bars; UTC timestamps and base/quote volume fields were valid. This satisfies the local cache feasibility gate.

The single next hypothesis is frozen in `docs/strategy_research/vwap_daily_acceptance_v1.md`: UTC-day anchored quote-turnover/base-volume VWAP; a close crosses VWAP and holds on the new side for a second completed bar; enter next open; exit on a close back through VWAP or flatten at the UTC-day boundary; 2×ATR(14) protective stop. The 00:00 UTC anchor is explicitly a research convention, not an exchange-defined session. The signal family, YAML and deterministic tests are now committed. Status is **IMPLEMENTED — AWAITING LOCAL TESTS**; after tests pass, run the unchanged five-asset baseline. Do not test alternate anchors, hold lengths or VWAP behaviours.


## VWAP acceptance screen result (2026-12-03)

The frozen UTC-day VWAP acceptance strategy produced deeply negative base and stress returns on all five instruments. Mean base return was -94.28%, mean stress return -98.15%, and mean drawdown -94.54%. It generated 9,418 trades. The exact hypothesis is **REJECTED_SCREEN** and retired; do not tune turnover or add post-hoc filters.

## Next candidate: normalized Ease of Movement continuation (2026-12-03)

The next candidate is frozen in [normalized_eom_continuation_v1.md](normalized_eom_continuation_v1.md). It measures normalized midpoint displacement and candle range relative to current quote turnover, with prior rolling medians used for scale normalization and trigger magnitude. This differs from CMF's close-location-weighted volume pressure. The candidate was implemented and screened; it is now **REJECTED_SCREEN**. All five assets lost approximately 100% of equity, with 37,267 trades and mean profit factor 0.387. Do not tune the formula or add filters.


## Normalized EOM continuation implementation (2026-12-03)

The frozen normalized EOM contract is implemented in `signals.py`, registered as `strategies/normalized_eom_continuation_v1.yaml`, and covered by deterministic tests in `tests/test_engine.py`. It uses quote turnover only, a 96-bar prior median turnover reference, a 96-bar prior median absolute EOM trigger, zero-cross exit and the shared 2×ATR(14) stop. Status is **IMPLEMENTED — AWAITING LOCAL TESTS**. The next baseline is expected to contain 165 rows (33 YAML configurations × five assets), assuming every run completes. This is a forecast, not a claim that tests or backtests have run. Do not trigger CI.


## Normalized EOM continuation screen result (2026-12-03)

Artifact: `results/fresh_baseline_20261203T013621Z.csv`. All five instruments lost approximately 100% of equity; mean base return -99.9976%, mean stress return -100.0000%, mean drawdown -99.9977%. The run recorded 37,267 trades and mean profit factor 0.387. Decision: **REJECTED_SCREEN**. The exact hypothesis is retired. Do not tune the threshold, normalization, exit, or add filters to reduce turnover. The artifact remains unchanged.
