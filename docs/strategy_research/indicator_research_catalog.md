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
4. ~~CMF pressure persistence~~ — **MIXED_NOT_UNIVERSAL (2026-12-03)**. The frozen five-asset screen failed to demonstrate a universal edge; do not tune or cosmetically recreate the same pressure-persistence hypothesis.
5. ~~VWAP acceptance/rejection~~ — **REJECTED_SCREEN**. The frozen UTC-day acceptance hypothesis lost heavily on all five instruments; do not create cosmetic VWAP variants.
6. ~~Normalized Ease of Movement (EOM) continuation~~ — **REJECTED_SCREEN**. The exact normalized movement-per-quote-turnover hypothesis lost approximately 100% on all five assets and generated 37,267 trades. Do not tune or create cosmetic variants of this rule.

Keltner width should not be run as a parallel clone of the Bollinger compression hypothesis. Aroon directional persistence v1 has completed its baseline and is **MIXED_NOT_UNIVERSAL**; its exact hypothesis is retired from tuning and cosmetic variants. MFI, ROC and Ulcer Index remain exploratory.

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

The UTC-day VWAP acceptance hypothesis was implemented and screened. It produced deeply negative returns on all five assets and is now **REJECTED_SCREEN** (see the screen result below). Do not test alternate anchors, hold lengths or VWAP behaviours.


## VWAP acceptance screen result (2026-12-03)

The frozen UTC-day VWAP acceptance strategy produced deeply negative base and stress returns on all five instruments. Mean base return was -94.28%, mean stress return -98.15%, and mean drawdown -94.54%. It generated 9,418 trades. The exact hypothesis is **REJECTED_SCREEN** and retired; do not tune turnover or add post-hoc filters.

## Normalized EOM continuation screen result (2026-12-03)

Artifact: `results/fresh_baseline_20261203T013621Z.csv`. All five instruments lost approximately 100% of equity; mean base return -99.9976%, mean stress return -100.0000%, mean drawdown -99.9977%. The run recorded 37,267 trades and mean profit factor 0.387. Decision: **REJECTED_SCREEN**. The exact hypothesis is retired. Do not tune the threshold, normalization, exit, or add filters to reduce turnover. The artifact remains unchanged.


## Aroon directional persistence hypothesis frozen (2026-12-03)

The next candidate is `aroon_directional_persistence_v1`, with its contract recorded in `docs/strategy_research/aroon_directional_persistence_v1.md`. It measures the age of rolling highs/lows over 96 completed 15m bars and trades an Aroon Oscillator cross beyond ±50, exiting at the zero line with the common 2×ATR(14) protective stop. It deliberately does not require a new high/low or price-channel break, so it is not a Donchian breakout replacement. It also differs from the rejected ADX/DMI transition by measuring extremum recency rather than smoothed directional movement and ADX strength. Status is **HYPOTHESIS_FROZEN** only; implementation, tests and baseline have not been completed or authorized.


## Aroon directional persistence implementation (2026-12-03)

The frozen Aroon contract has been implemented in `signals.py` and registered as `strategies/aroon_directional_persistence_v1.yaml`. Deterministic tests cover most-recent-extreme tie handling, formula values, invalid OHLC, threshold transitions, zero-line exits, warm-up and config validation. Status: **IMPLEMENTED_AWAITING_LOCAL_TESTS**. The owner must run local tests before adding the strategy to a baseline. No CI was triggered and no test result is claimed by this review.


## Aroon directional persistence screen result (2026-12-03)

Artifact: `results/fresh_baseline_20261203T023657Z.csv`. The 34-strategy × five-asset baseline completed with all 170 rows `status=ok`. Aroon returned BTC -22.81% base / -31.84% stress, ETH -11.86% / -22.10%, SOL -33.45% / -41.03%, BNB +23.31% / +8.79%, and XRP -40.55% / -47.41%. Mean base return was -17.07%, mean stress return -26.72%, mean drawdown -34.64%, with 1027 trades. Decision: **MIXED_NOT_UNIVERSAL**. BNB is the only positive instrument at both cost levels; do not create an asset-specific variant or tune the frozen hypothesis. Funding coverage remains incomplete (BTC 34.28%, all other assets 0%). Preserve the artifact unchanged.


## Bollinger compression breakout v1 — next candidate (2026-12-03)

The next selected test is `bb_compression_breakout_v1`, now frozen and implemented. It is distinct from the retired CHOP-to-expansion rule: the trigger is a close-confirmed escape from a 20/2 Bollinger envelope, and the setup requires a preceding low-bandwidth state (current width at/below the prior 96-bar 10th percentile) within the previous 12 completed bars. Exit occurs on a close back inside the outer band, with the common 2×ATR(14) stop. Contract: `docs/strategy_research/bb_compression_breakout_v1.md`.

Status: **IMPLEMENTED — AWAITING LOCAL TESTS**. Run the targeted tests and full suite locally before the next fresh baseline. Expected result size: 175 rows (35 strategies × five instruments), if all runs complete. No parameter or asset-specific changes are permitted after results are inspected.


## Bollinger compression breakout screen result (2026-12-04)

Artifact: `results/fresh_baseline_20261203T213658Z.csv`. The 40-strategy × five-asset baseline completed with all 200 rows `status=ok`. Bollinger results were BTC -66.81% base / -78.94% stress, ETH -58.65% / -73.23%, SOL -66.00% / -78.19%, BNB -69.39% / -80.65%, and XRP -64.10% / -76.83%. Mean base return was -64.99%, mean stress return -77.57%, mean drawdown -67.38%, mean profit factor 0.374, with 3,712 trades. Decision: **REJECTED_SCREEN**. Retire the exact hypothesis; no tuning, asset exclusions or ticker-specific variants. Funding coverage remains incomplete. Preserve the artifact unchanged.

The next indicator candidate must be selected as a genuinely distinct hypothesis, not another Bollinger/CHOP compression breakout, ADX/DMI transition, VWAP reclaim, EOM continuation, or Aroon extremum-recency variant. The existing catalog's simple MFI and ROC ideas remain duplicates of RSI mean reversion and momentum; do not revive them as cosmetic variants.




## Multi-timeframe structure-break hypothesis (2026-12-04, revised)

The current candidate is **MTF structure-break v1**, documented in `docs/strategy_research/mtf_bearish_structure_break_v1.md`. Timeframes are now **1H regime, 15m confirmation, and 5m entry/execution**. The strategy is bidirectional: 1H close below/above EMA(50) defines bearish/bullish regime; 15m MACD line and histogram must match direction and confirm a swing-low break for shorts or swing-high break for longs; 5m entry requires a fresh same-direction structure break, matching MACD histogram sign, and RSI(14) below 50 for shorts or above 50 for longs. Subjective trendlines are replaced by causal 2-left/2-right pivots. Risk is a 2×5m ATR(14) initial stop and fixed 3R target, with conservative stop-first handling if both levels are touched in one 5m candle. A 15m setup remains valid for the next three completed 5m candles and can produce at most one entry. Status: **HYPOTHESIS_FROZEN — IMPLEMENTATION AND DATA-ALIGNMENT GATE PENDING**. Initial baseline scope is BTC, SOL, BNB and XRP; ETH is temporarily excluded because its 5m execution cache is missing. This is a four-asset screen, not a five-asset universal pass. Add ETH only after restoring and auditing its 5m cache. No implementation or baseline result is claimed yet.


## EMA50 + RSI + MACD multi-timeframe family (2026-12-04)

A new family has been specified in `docs/strategy_research/ema50_rsi_macd_mtf_family_v1.md`. It uses EMA(50) as a directional regime anchor and RSI(14)/MACD(12,26,9) for momentum confirmation and entry timing across two completed timeframes. It is explicitly not a fast/slow EMA crossover or RSI mean-reversion strategy.

The frozen initial matrix contains 24 candidates:
- MTF-A through MTF-H core entry variants, each on 1H/15m and 15m/5m.
- Four single-filter ablations on MTF-A (ADX/DMI, ATR activity percentile, relative volume and CCI), each on both timeframe pairs.

Long and short rules are mirrored. All variants share a common stop/exit contract, completed-candle alignment, the standard five-instrument baseline when data exists, and the existing no-tuning/no-ticker-specific-exception policy. Status: **FAMILY_SPECIFIED — IMPLEMENTATION NOT STARTED**. Do not start the baseline until implementation and deterministic tests pass locally. No multi-filter combinations or additional variants may be added after seeing results.


## Auction effort-result acceptance screen result (2026-12-04)

Artifact: `results/fresh_baseline_20261204T101754Z.csv` (175 successful rows). The auction rows were negative on all five assets at base and stress costs: mean base return -14.88%, mean stress return -23.95%, mean max drawdown -27.70%, and 940 trades. Decision: **REJECTED_SCREEN**. Retire the exact binned-profile / two-bar-acceptance / elevated-effort-and-body hypothesis; do not tune thresholds or add post-result filters.


## EMA50 RSI MACD multi-timeframe family

Defined as a 24-run frozen matrix: MTF-A..H with no overlay plus one-at-a-time ADX, ATR, VOL, and CCI overlays, each on 1H/15m and 15m/5m. The signal builder is integrated with the shared execution engine; strategy performance remains untested. See `ema50_rsi_macd_mtf_family_v1.md` for frozen rules and test gates.


## EMA50 bounce trend-follow v1 (2026-12-05)

A distinct price-rejection hypothesis has been frozen in `ema50_bounce_trend_follow_v1.md` and implemented as `ema50_bounce_trend_v1`. It uses a completed 1H close relative to a rising/falling EMA(50), plus a 15m wick touch and close rejection of its EMA(50), with candle direction confirmation. Entries execute at the next 15m open. Exit on a 15m EMA50 close cross or loss of the completed 1H EMA50 regime; common stop is 2×15m ATR(14), close-evaluated and filled next open. No RSI/MACD/ADX/volume/CCI filters. Status: **REJECTED — NOT UNIVERSAL**. The complete local suite passed (441 tests); the frozen five-asset baseline completed 5/5 runs. Base returns were BTC -73.46%, ETH -72.59%, SOL -76.63%, BNB -76.85%, XRP -80.31%; mean -75.97%. Stress returns ranged from -84.44% to -89.15%. Mean max drawdown was -77.80%, mean PF 0.526, across 4,847 trades. No tuning or asset-specific rescue. Full result and funding-coverage caveat are recorded in `ema50_bounce_trend_follow_v1.md` and `results/fresh_baseline_20261204T214525Z.csv`.


## Donchian 96/48 breakout with ATR risk v1 (2026-12-05)

A new frozen experiment is defined in `donchian_atr_breakout_v1.md` and registered as `strategies/donchian_atr_breakout_v1.yaml`. It enters on a completed 15m close outside the previous 96-bar Donchian channel and exits on a close outside the opposite 48-bar channel. The shared 2×ATR(14) protective stop is active. Unlike the older generic Donchian configurations, this experiment disables higher-timeframe EMA alignment and volume confirmation. This distinction matters because the prior 2026-12-04 baseline showed mixed/negative results for existing 20/10, 48/24, 96/48 EMA-gated and 192/96 volume-confirmed Donchian configurations; those are historical evidence, not a reason to sweep parameters. The new hypothesis tests only the frozen 96/48 no-EMA-gate configuration with ATR risk. Long/short rules are symmetric and the same configuration applies to all five instruments. Status: **REJECTED — NOT UNIVERSAL**. The frozen five-asset baseline completed all five runs successfully. Artifact: `results/fresh_baseline_20261204T222300Z.csv`. Base returns were BTC -11.55%, ETH +5.88%, SOL -33.15%, BNB -16.62%, XRP -50.14%; mean base return -21.11%. Stress returns were negative on all five (mean -29.22%); mean max drawdown -35.35%, mean profit factor 0.809, across 906 trades. ETH was the only positive base asset and turned negative under stress. Funding coverage was 34.28% for BTC and 0% for the other four instruments, so results are not funding-complete. The exact hypothesis is retired: no tuning, no channel-length sweeps, no added filters, and no ticker-specific variants. Preserve the result artifact unchanged.


## LSR-01 liquidity sweep reclaim trend continuation (2026-12-05)

The next proposed test is frozen in `lsr01_liquidity_sweep_reclaim_v1.md`. It uses a 4H EMA(50/200) directional regime, a 1H retest of a previously confirmed structure level, a 15m sweep-and-close-reclaim of a confirmed swing, and a 5m reclaim-candle break with relative-volume confirmation. This differs from the rejected MTF structure-break strategy: it requires a failed break and reclaim before continuation, rather than a same-direction structure break on 15m followed by another same-direction break on 5m. It also differs from the prior volume-climax exhaustion-reversal screen: volume is only a participation condition on the 5m trigger, not the reversal thesis.

Status: **MIXED_NOT_UNIVERSAL — SCREENED AND RETIRED (2026-12-05)**. The owner reported 17 focused LSR-01 tests and the complete 460-test suite passed before running the dedicated baseline. Artifact: `results/lsr01_baseline_20261205T013540Z.csv`; per-asset base-cost trades, equity curves and SHA-256 data manifests are preserved alongside it. Base returns were BTC -1.79%, ETH -1.67%, SOL +5.02%, BNB +0.78%, XRP -4.52%; stress returns were -1.96%, -1.78%, +5.11%, +0.69%, -4.76%. Mean base return was approximately -0.43%, mean stress return approximately -0.54%, and mean base max drawdown approximately -3.16%. Only two of five assets were positive, with just 14 trades total (12 stop exits and two 3R target exits). The apparent SOL result is one winning trade, not a demonstrated edge. Funding coverage was 34.28% for BTC and 0% for the other four assets; no funding observations affected the recorded trades, so the results are not fully funding-adjusted. Decision: **MIXED_NOT_UNIVERSAL**. Retire this exact LSR-01 hypothesis; do not tune its pivots, event windows, volume threshold, stop buffer, target or asset scope, and do not create a SOL/BNB-only rescue. The small sample is a further reason not to promote it. The stress result can be slightly better than base because the frozen contract recalculates the 3R target from the actual slippage-adjusted entry fill; it is not a like-for-like fixed-target replay. This review inspected committed artifacts and owner-reported tests; it did not execute tests or backtests and did not trigger CI.
