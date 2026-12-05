# Strategy registry

Purpose: prevent repeated exploration of the same failed hypothesis and keep every strategy's status explicit.

The clean baseline has been run with the current engine and reviewed. Historical results remain in the repository as provenance; they are not silently mixed with the new baseline.

## Status definitions

- **HYPOTHESIS_FROZEN** — a distinct candidate has a frozen contract but is not yet implemented or baseline-ready.
- **IMPLEMENTED_AWAITING_LOCAL_TESTS** — code and deterministic tests are committed; the owner must confirm targeted and full local test passage before baseline.
- **REJECTED_SCREEN** — code, configuration and deterministic tests are committed; the owner has not yet confirmed local test passage.
- **REJECTED_SCREEN** — signal code, configuration and deterministic tests are committed; owner must run local tests before the baseline.
- **PENDING_BASELINE** — implemented and tested locally; not yet scored under the clean cross-asset protocol.
- **HISTORICALLY_WEAK** — prior research was materially negative or failed robustness/cost checks; do not recreate the same signal hypothesis as a new strategy.
- **HISTORICALLY_PROMISING_UNCONFIRMED** — prior result was positive in at least one study but had major selection, sample, or cross-asset limitations; not an approved strategy.
- **REJECTED_SCREEN** — failed the predeclared clean cross-asset screen (no positive base-cost result on any of the five instruments); do not recreate the same hypothesis. This is a research-screen decision, not proof it can never work.
- **MIXED_NOT_UNIVERSAL** — positive on some instruments but materially negative on others or fails the common cost stress; do not call it universal or promote it.
- **RETAIN_FOR_FURTHER_VALIDATION** — positive and reasonably robust across the complete fixed universe and common cost stress without per-ticker tuning; still requires complete funding, untouched forward and paper validation.
- **SUPERSEDED** — replaced by a methodologically corrected run or engine version; retain only as historical evidence.

## Existing strategy families: prior evidence

Historical labels are retained as provenance. The clean-baseline classifications below are separate and take precedence for deciding what hypotheses not to repeat.

| Family / variants | Prior evidence | Registry status | Do not recreate as |
|---|---|---|---|
| EMA trend — fast | Strongly negative after costs, high turnover and deep drawdown | HISTORICALLY_WEAK | Faster EMA crossover with similar trend-following state logic |
| EMA trend — slow | Negative net on original BTC study; modest cost sensitivity improvement did not establish robust edge | HISTORICALLY_WEAK | Slower EMA crossover with only minor span changes |
| EMA trend — altbias | Strongly negative, high drawdown | HISTORICALLY_WEAK | Same EMA crossover with only a faster HTF bias pair |
| EMA trend — conservative | Positive in one BTC year, but lumpy monthly returns, large drawdown and high dependence on one market regime | HISTORICALLY_PROMISING_UNCONFIRMED | Same EMA alignment/crossover with cosmetic parameter changes |
| Donchian breakout — fast | Strongly negative after costs | HISTORICALLY_WEAK | Faster Donchian breakout with similar entry/exit structure |
| Donchian breakout — altbias | Strongly negative after costs | HISTORICALLY_WEAK | Same Donchian breakout with only HTF bias changes |
| Donchian breakout — slow / conservative | Positive in one BTC year; correlated with EMA trend winners and not independently validated cross-asset | HISTORICALLY_PROMISING_UNCONFIRMED | Same Donchian breakout with nearby lookbacks or minor HTF edits |
| Bollinger + RSI mean reversion — all roles | Negative net across the tested variants; some positive gross results were consumed by costs | HISTORICALLY_WEAK | Same band-deviation + RSI extreme + mean exit logic |
| Return-threshold + volume momentum — all roles | Negative or too weak across tested variants | HISTORICALLY_WEAK | Same lookback-return threshold with minor volume/threshold edits |
| ATR stop / trailing stop overlays | No consistent improvement; trailing exits reduced returns across prior tests | HISTORICALLY_WEAK | Same fixed ATR stop/trailing overlay applied to an existing signal |
| Profit-lock / giveback overlay | Positive initial study, but selection and fold-reset methodology limitations; no reliable universal/cross-asset confirmation | HISTORICALLY_PROMISING_UNCONFIRMED | Same delayed peak-giveback exit with nearby trigger/fraction settings |
| Re-entry after profit-lock exit | Worsened results for most tested variants | HISTORICALLY_WEAK | Same immediate/fresh-extreme re-entry after giveback exit |
| LSR-01 liquidity sweep reclaim continuation | 4H trend regime → 1H confirmed-level retest → 15m sweep/reclaim → 5m volume-confirmed break; fixed 3R and intrabar stop-first execution | MIXED_NOT_UNIVERSAL — RETIRED | Five-asset baseline produced 14 trades, mean base return -0.43%, only 2/5 assets positive; no tuning or SOL/BNB-only rescue |

## Clean baseline outcome (2026-12-02)

`results/fresh_baseline_20261202T081647Z.csv` contains **125 successful rows**: 25 YAML configurations × five instruments (BTC, ETH, SOL, BNB, XRP). There are no failed rows. Test interval: 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 unscored calendar days of warm-up. All rules/indicator parameters were unchanged; no optimization was performed.

The baseline is a screen, not a profitability certification. Base costs are 5 bp fee + 2 bp slippage per side. The stress column uses 5 bp fee + 5 bp slippage per side (total stress costs, not an extra 5 bp added to both base components). Funding is materially incomplete: BTC coverage is 34.28%; ETH, SOL, BNB and XRP coverage is 0%. Thus returns, especially for the four alt instruments, are not fully funding-adjusted and may be optimistic.

### Cross-asset classification

| Family / variants | Clean screen result | Registry status | Do not recreate as |
|---|---|---|---|
| Momentum (fast, slow, conservative, altbias) | Every variant negative on all five instruments at base costs; all negative under stress | **REJECTED_SCREEN** | Return-threshold / volume momentum with nearby thresholds or lookbacks |
| Mean reversion (fast, slow, conservative, altbias) | Every variant negative on all five instruments at base costs; all negative under stress | **REJECTED_SCREEN** | Same Bollinger deviation + RSI extreme + mean-exit hypothesis |
| EMA trend — fast and altbias (including no-flat twins) | No positive base-cost instrument across the five; very high drawdown/turnover in fast variants | **REJECTED_SCREEN** | Faster EMA crossover/alignment or cosmetic HTF-bias edits |
| Donchian breakout — fast and altbias | No positive base-cost instrument across the five; fast variant has especially deep drawdowns | **REJECTED_SCREEN** | Faster channel breakout or minor HTF-bias variants |
| EMA trend — slow, conservative, low-turnover | At most one of five instruments positive at base costs per configuration; no broad cross-asset confirmation | **MIXED_NOT_UNIVERSAL** | Similar EMA crossover with small span/turnover edits |
| Donchian breakout — slow and conservative (without giveback) | Only two of five positive at base costs; stress removes most or all positives | **MIXED_NOT_UNIVERSAL** | Nearby Donchian entry/exit lookbacks |
| Giveback overlays on slow breakout, conservative breakout and EMA conservative | Slow breakout + giveback is the strongest row set: BTC +33.6%, ETH +13.3%, SOL +11.5%, BNB +7.3%, XRP −38.9% at base; stress remains positive on the first four but XRP is −42.4%. Other giveback variants are weaker and mixed. | **MIXED_NOT_UNIVERSAL** | Same delayed peak-giveback overlay or nearby trigger/fraction settings |

No strategy currently earns **RETAIN_FOR_FURTHER_VALIDATION** under a ticker-universal standard. The slow Donchian + giveback variant is the strongest historical comparison, but the XRP loss and drawdown (−44.3%) make it unsuitable as a universal candidate. Do not tune it for XRP or drop XRP to rescue the result.

### Asset-level context

Across all 25 configurations, average base return was negative on every instrument: BTC −18.4%, ETH −31.4%, SOL −13.5%, BNB −27.7%, XRP −36.3%. The number of positive base-cost configurations was BTC 7/25, ETH 2/25, SOL 8/25, BNB 1/25 and XRP 0/25. Under the common stress case, positive rows fell to BTC 6/25, ETH 1/25, SOL 4/25, BNB 1/25 and XRP 0/25.

### Interpretation and limitations

- The baseline is a fixed historical screen, not independent out-of-sample evidence; it covers one 2026 interval.
- Funding coverage is insufficient to make a fully net-of-funding comparison. Do not treat missing funding as zero economic cost.
- A positive result on one instrument does not justify ticker-specific tuning or excluding losing instruments.
- The starter and no-flat twins can produce duplicate rows because the runner deliberately disables funding-time forced-flat behavior for every configuration; they are not independent hypotheses.
- Keep every row, including losses, in the artifact. Do not overwrite it with later runs.

The baseline protocol remains:
- Every YAML recursively under `strategies/`.
- BTC, ETH, SOL, BNB and XRP on the same fixed date interval.
- 60 calendar days of unscored warm-up.
- Unchanged signal parameters; $10,000 starting equity, 100% allocation, 1x leverage, no forced flat, cached funding only where present, no margin proxy.
- Base 5 bp fee + 2 bp slippage per side; stress 5 bp fee + 5 bp slippage per side.
- No optimization, per-asset override, performance-based asset exclusion or cherry-picked dates.


## Trend pullback continuation v1 — screened and retired

| Strategy | Rules | Status | Screen result |
|---|---|---|---|
| `trend_pullback_v1` | 15m EMA(20/50) pullback reclaim; 1H EMA(50/200) regime; next-bar-open execution | **REJECTED_SCREEN** | Negative net return on all five instruments at base costs and again under stress; no ticker-specific rescue or parameter retuning |

The refreshed artifact `results/fresh_baseline_20261202T090242Z.csv` contains 130 rows (26 configurations × five instruments), all status `ok`. The five `trend_pullback_v1` results were:

| Instrument | Base net return | Base max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -43.10% | -49.44% | 442 | 0.60 | -56.37% |
| ETH | -42.02% | -54.85% | 447 | 0.70 | -55.67% |
| SOL | -15.71% | -29.16% | 439 | 0.91 | -35.25% |
| BNB | -37.05% | -50.36% | 446 | 0.65 | -51.84% |
| XRP | -35.99% | -39.03% | 486 | 0.78 | -52.22% |

All five assets lost money at base costs; all five deteriorated further under stress. The family meets the predeclared `REJECTED_SCREEN` rule. Do not recreate this same pullback-reclaim hypothesis through small EMA-period changes, extra filters, ticker exclusions or date selection. A future proposal must be a materially different market hypothesis.

This is a research-screen retirement, not proof that every possible pullback strategy is universally unworkable. The run is one historical interval, and funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), so the figures are not fully funding-adjusted. The runner reports all 130 rows successful; this repository audit did not execute pytest and did not trigger CI. Preserve both baseline CSVs unchanged.

## Next registered hypothesis: failed range-break reversal v1

| Strategy | Rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `range_sweep_reversal_v1` | 15m wick pierces the prior 96-bar high/low, then closes back inside the prior range and in its near-boundary half; enter against the failed extension; stop at the sweep candle extreme; target the prior range midpoint | **PENDING_BASELINE** | One fixed lookback and identical long/short rules across BTC, ETH, SOL, BNB and XRP; no trend gate, oscillator, volume filter, parameter sweep or ticker override |

This is a failed-auction / rejected-range-extension hypothesis, not a trend continuation, close-through Donchian breakout or Bollinger/RSI mean-reversion rule. It uses OHLC only; the phrase "range sweep" does not imply order-book liquidity was observed. Signal levels are frozen from the entry candle, signals are close-based and fills are next-bar-open. If both range extremes are swept in one candle, the signal is ignored as ambiguous.

The baseline must evaluate this exact frozen configuration across all five assets and the same date/cost protocol. The expected artifact will contain 135 rows (27 YAMLs × five instruments), assuming all runs complete. Do not change the lookback or exit levels after inspecting results.

## New strategy admission rule

A new strategy must express a materially different market hypothesis—not just a new parameterization of a registered weak family. It must use the same rules across all eligible instruments. Its hypothesis, rules, evaluation period, universe and cost assumptions must be documented before results are inspected.

## Auction volume effort/result v1 — screened and retired (2026-12-03)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `auction_volume_effort_v1` | OHLCV proxy for effort/result: relative volume, ATR-normalized spread, rolling volume-weighted POC proxy, rolling 30th/70th typical-price Value Area proxies; absorption/exhaustion confirmation plus VAH/VAL acceptance/reclaim entries; POC-cross exits | **REJECTED_SCREEN** | One exact rule across BTC, ETH, SOL, BNB and XRP; no direct order-flow substitution, ticker override, parameter sweep or asset exclusion |

The implementation is in `signals.py` under the `auction_volume_effort` family, with configuration in `strategies/auction_volume_effort_v1.yaml` and the frozen contract in `docs/strategy_research/auction_volume_effort_v1.md`. It explicitly treats the Facebook post’s order-flow concepts as an OHLCV proxy: candle data cannot observe aggressive/passive orders or true volume-at-price. The eight source charts are preserved under `docs/strategy_research/assets/auction_volume_effort/`.

## Auction volume effort/result v2 — ablation screen (2026-12-04)

| Variants | Controls | Status | Validation scope |
|---|---|---|---|
| `auction_volume_effort_v2_throttle`, `auction_volume_effort_v2_acceptance`, `auction_volume_effort_v2_anti_churn`, `auction_volume_effort_v2_combined` | Prior-only volatility throttle, three-bar Value Area acceptance/reclaim, POC-exit hysteresis and cooldown tested independently and combined | **PENDING_BASELINE** | BTC-only diagnostic screen; the checkout currently lacks ETH/SOL/BNB/XRP 15m execution data |

The four variants passed the full repository test suite. On BTC, the combined variant improved the v1 net return from −60.76% to −13.85%, reduced maximum drawdown from −68.23% to −28.69%, and reduced trades from 1,085 to 463. It remained negative in-sample with profit factor below 1.0, so it is not eligible for `RETAIN_FOR_FURTHER_VALIDATION`. The v2 contract is documented in `docs/strategy_research/auction_volume_effort_v2.md`; results are in `results/auction_volume_effort_v2_btc_comparison.md` and `.csv`. Do not promote or tune v2 until the same frozen variants are tested across the full five-asset universe and common stress costs.

The frozen five-asset screen produced negative base-cost returns on every instrument: BTC -60.76%, ETH -73.18%, SOL -59.52%, BNB -78.71%, XRP -66.54%. Under the common stress case (5 bp fee + 5 bp slippage per side), returns were BTC -79.55%, ETH -86.73%, SOL -79.61%, BNB -89.31%, XRP -83.57%. The hypothesis is retired from cosmetic tuning; do not change the thresholds, exclude losing assets, or claim that the source post’s order-flow framework was validated. Results are preserved in `results/auction_volume_effort_v1_cross_asset.csv` and `results/auction_volume_effort_v1_cross_asset_stress.csv`; funding coverage remains incomplete outside BTC.

## Failed range-break reversal v1 — screened and retired (2026-12-02)

The refreshed clean baseline is committed in `b668eab` and contains 135 successful rows: 27 YAML configurations × BTC, ETH, SOL, BNB and XRP. It uses the same fixed interval (2026-03-02 inclusive to 2026-11-27 exclusive), 60 unscored warm-up days, unchanged strategy parameters and common base/stress costs. No strategy/asset run failed.

| Instrument | Base net return | Max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -53.32% | -57.71% | 494 | 0.74 | -65.31% |
| ETH | -23.43% | -39.13% | 416 | 0.91 | -40.36% |
| SOL | -72.35% | -74.06% | 502 | 0.68 | -79.56% |
| BNB | -60.04% | -61.06% | 527 | 0.66 | -70.90% |
| XRP | -72.91% | -75.19% | 566 | 0.68 | -80.73% |

**Decision: REJECTED_SCREEN.** The hypothesis lost on all five instruments at base costs and deteriorated further under stress. Mean base return was -56.4%, mean stress return -67.4%, mean max drawdown -61.4%, with roughly 501 trades per instrument on average. Do not recreate the same prior-range wick sweep / close-back-inside / fade-to-midpoint hypothesis with a nearby lookback, altered boundary fraction, ticker exclusion or cosmetic stop/target changes. A future proposal must express a materially different market hypothesis.

The broader result table reinforces that most existing families remain weak. `breakout_slow_giveback_v3` is the strongest row set by mean base return (+5.4%), positive on BTC/ETH/SOL/BNB but -38.9% on XRP; mean stressed return is slightly negative (-0.6%). It remains **MIXED_NOT_UNIVERSAL**, not a candidate to rescue by excluding XRP. No configuration qualifies for `RETAIN_FOR_FURTHER_VALIDATION` under the universal standard.

Funding remains materially incomplete: BTC coverage is 34.28%; ETH/SOL/BNB/XRP are 0%. Treat all reported returns as not fully funding-adjusted, potentially optimistic. This is one historical screen, not independent forward validation. Preserve the 135-row CSV unchanged. The repository review did not run pytest or trigger CI.


## Volume-climax exhaustion reversal v1 — screened; not universal (2026-12-02)

| Strategy | Rules | Status | Screen result |
|---|---|---|---|
| `volume_climax_exhaustion_v1` | Relative volume >= 3.0 and true range >= 2.0 ATR(96); close in outer 20% of candle; one opposite-colour next-bar confirmation beyond the climax midpoint; next-open entry; frozen climax-extreme stop and 2R target | **MIXED_NOT_UNIVERSAL** | Positive on BTC, SOL and BNB at base costs; negative on ETH and XRP. Stress results retain the same three winners but the five-asset mean turns negative. No ticker-specific rescue. |

The owner ran the frozen 28-configuration baseline and pushed `results/fresh_baseline_20261202T094852Z.csv`. It contains 140 rows (28 configurations × BTC, ETH, SOL, BNB and XRP); all 140 report `status=ok`. The evaluation interval, warm-up, costs and execution assumptions match the common baseline protocol. No strategy parameters were changed after inspection.

| Instrument | Base net return | Max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | +8.57% | -10.32% | 68 | 1.25 | +4.23% |
| ETH | -3.69% | -14.38% | 49 | 0.89 | -6.47% |
| SOL | +8.48% | -12.35% | 37 | 1.27 | +6.10% |
| BNB | +6.11% | -14.16% | 53 | 1.22 | +2.79% |
| XRP | -15.09% | -19.84% | 38 | 0.56 | -17.02% |

Mean base return is +0.88%; mean stressed return is -2.07%. Only three of five instruments are positive in both cases. The result is materially better than the previously rejected hypotheses on several instruments, but it fails the universal rule and is not promoted to `RETAIN_FOR_FURTHER_VALIDATION`. XRP is a meaningful loss, not an outlier to remove; ETH is also negative. The low trade counts (37–68 per instrument) make the screen relatively sparse.

Keep the exact hypothesis retired from tuning: do not adjust volume/ATR thresholds, close-location boundaries, confirmation timing, target, or stop to rescue ETH/XRP. A later materially different idea may be considered, but not a cosmetic variant of this same event/confirmation rule.

The frozen hypothesis contract remains in `docs/strategy_research/volume_climax_exhaustion_v1.md`. Funding coverage is still incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), so returns are not fully funding-adjusted. This is one historical interval, not independent forward validation. Preserve the 140-row CSV unchanged. The repository review inspected committed results only; it did not execute pytest or trigger CI.

## Choppiness-to-volatility expansion v1 — pending baseline

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `choppiness_volatility_expansion_v1` | 15m CHOP(96) crosses down through 61.8 while ATR(14) exceeds its preceding 96-bar mean; candle body sets direction; exit when CHOP returns to 61.8; shared close-based 2×ATR(14) stop | **PENDING_BASELINE** | Identical rule across BTC, ETH, SOL, BNB and XRP; no channel breakout, HTF gate, volume filter, parameter sweep, ticker override or asset exclusion |

This tests a regime transition plus volatility expansion, not a price-channel breakout. The signal does not require a new high/low. Its full frozen formula, warm-up, exit and screening contract is in `docs/strategy_research/choppiness_volatility_expansion_v1.md`. Do not tune the CHOP threshold/period, ATR period/reference, stop or candle-direction rule after inspecting results. If it fails, retire this exact hypothesis rather than creating cosmetic variants.


## Choppiness-to-volatility expansion v1 — screened and retired (2026-12-02)

The owner ran the frozen 29-configuration baseline and pushed `results/fresh_baseline_20261202T171146Z.csv`. It contains **145 rows** (29 YAML configurations × BTC, ETH, SOL, BNB and XRP); all 145 rows report `status=ok`. The evaluation interval is 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 unscored calendar days of warm-up and the unchanged common execution/cost protocol.

| Instrument | Base net return | Max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -0.73% | -6.16% | 5 | 0.82 | -1.03% |
| ETH | -12.70% | -12.70% | 10 | 0.01 | -13.23% |
| SOL | -10.83% | -20.16% | 12 | 0.26 | -11.47% |
| BNB | -4.43% | -6.40% | 5 | undefined | -4.72% |
| XRP | -0.005% | -18.38% | 25 | 1.00 | -1.49% |

**Decision: `REJECTED_SCREEN`.** No instrument produced a positive base-cost return; every instrument was negative under the common stress case as well. Mean base return was -5.74%, mean stressed return -6.39%, and mean max drawdown -12.76%. XRP was effectively flat before costs but still slightly negative; it is not a positive exception. The very low trade counts (5–25 per instrument) also mean the result is sparse, but sparsity does not justify tuning or extending this exact hypothesis.

Retire this precise CHOP(96) 61.8 down-cross plus ATR(14) expansion / candle-direction entry and CHOP-regime exit. Do not optimize the CHOP threshold/period, ATR reference, stop, or direction rule; do not add gates or exclude assets. A future indicator proposal must test a materially different market hypothesis rather than a cosmetic variant of this one.

Funding coverage remains incomplete: BTC 34.28%; ETH, SOL, BNB and XRP 0%. Results are not fully funding-adjusted and may be optimistic. This is one historical screen, not independent forward validation. Preserve the 145-row CSV unchanged. This review inspected committed results only; it did not execute pytest or trigger CI.



## ADX/DMI directional-strength transition v1 — registered for baseline

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| adx_dmi_directional_transition_v1 | 15m Wilder DMI/ADX(14); enter only when ADX crosses from below 20 to at/above 20 while rising; +DI/-DI leadership sets direction; exit when ADX falls below 20 or DI leadership no longer supports the position; shared close-based 2×ATR(14) stop | **PENDING_BASELINE** | Identical rule across BTC, ETH, SOL, BNB and XRP; no EMA gate, channel breakout, CHOP/ATR gate, volume filter, parameter sweep, ticker override or asset exclusion |

The complete frozen formula, warm-up, entry/exit rules and decision contract are in docs/strategy_research/adx_dmi_directional_transition_v1.md. The signal family is adx_dmi_transition in signals.py and the registered configuration is strategies/adx_dmi_directional_transition_v1.yaml. The expected next full baseline contains 150 rows (30 YAML configurations × five instruments), assuming all runs complete. This is a forecast only; the baseline has not yet been run. Do not change the ADX period/threshold, DI rules, stop or exit after seeing results.


## ADX/DMI directional-strength transition v1 — screened and retired (2026-12-03)

The owner ran the frozen 30-configuration baseline and pushed `results/fresh_baseline_20261202T212043Z.csv`. It contains **150 rows** (30 YAML configurations × BTC, ETH, SOL, BNB and XRP); all 150 rows report `status=ok`. The evaluation interval is 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 unscored calendar days of warm-up and the common execution/cost protocol.

| Instrument | Base net return | Max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -40.59% | -47.96% | 418 | 0.68 | -53.78% |
| ETH | -29.00% | -40.99% | 433 | 0.82 | -45.25% |
| SOL | -59.69% | -60.38% | 463 | 0.63 | -69.49% |
| BNB | -49.01% | -50.21% | 490 | 0.65 | -62.02% |
| XRP | -53.46% | -55.61% | 452 | 0.63 | -64.53% |

**Decision: `REJECTED_SCREEN`.** No instrument was profitable at base costs or stress costs. Mean base return was -46.35%, mean stressed return -59.01%, and mean max drawdown -51.03%. The system generated 2,256 trades in total. The result is a broad failure, not an isolated asset or marginal cost sensitivity.

Retire this exact ADX(14) crossing above 20 with rising-strength / DI-leadership entry, ADX-or-DI exit and 2×ATR stop. Do not tune the period, threshold, DI direction, exits or stop; do not add gates or exclude assets. Any future ADX-related proposal must express a materially different market hypothesis, not a cosmetic variant.

Funding coverage remains incomplete: BTC 34.28%; ETH, SOL, BNB and XRP 0%. Returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the 150-row CSV unchanged. This review inspected committed results only; it did not execute pytest or trigger CI.


## CMF pressure persistence v1 — screened; mixed and retired (2026-12-03)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `cmf_pressure_persistence_v1` | 15m CMF(96); three consecutive closes beyond ±0.10; exit through ±0.05 release band; shared close-based 2×ATR(14) stop | **MIXED_NOT_UNIVERSAL** | Identical rule across BTC, ETH, SOL, BNB and XRP; no EMA/ADX/CHOP/RSI gate, breakout, divergence, volume spike filter, parameter sweep, ticker override or asset exclusion |

The full frozen formula, OHLCV validation, warm-up, persistence and exit contract is in `docs/strategy_research/cmf_pressure_persistence_v1.md`. Signal family is `cmf_pressure_persistence` in `signals.py`; configuration is `strategies/cmf_pressure_persistence_v1.yaml`. The frozen baseline has now been completed; see the screening record below. Do not alter CMF period, thresholds, persistence length, release levels or stop after seeing results.


### CMF pressure persistence v1 — baseline screen (2026-12-03)

The owner pushed `results/fresh_baseline_20261202T214121Z.csv`. It contains **155 rows** (31 strategy YAMLs × BTC, ETH, SOL, BNB and XRP); all rows report `status=ok`. The common evaluation interval is 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 unscored calendar days of warm-up.

| Instrument | Base return | Stress return | Max drawdown | Trades | Profit factor |
|---|---:|---:|---:|---:|---:|
| BTC | +7.98% | +0.72% | -13.25% | 116 | 1.126 |
| ETH | -16.00% | -20.34% | -24.80% | 88 | 0.755 |
| SOL | -1.88% | -7.16% | -21.10% | 92 | 0.972 |
| BNB | -1.87% | -9.23% | -27.42% | 130 | 0.970 |
| XRP | +0.58% | -5.45% | -23.19% | 103 | 1.009 |

Mean base return is **-2.24%**; mean stressed return is **-8.29%**; mean max drawdown is **-21.95%**. Only two of five instruments are positive at base costs, and only BTC remains positive under stress. Total sample is 529 trades.

**Decision: `MIXED_NOT_UNIVERSAL`.** The hypothesis does not meet the universal screen. ETH is materially negative, and all but BTC fail the stress case. The tiny positive XRP base return is not evidence of robust edge given its -5.45% stress return and -23.19% drawdown. Do not tune thresholds, persistence, period, release band or stop; do not add filters or exclude assets. Retire this exact CMF pressure-persistence hypothesis from cosmetic variants.

Funding coverage remains incomplete: BTC 34.28%; ETH, SOL, BNB and XRP 0%. Returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the 155-row CSV unchanged. This review inspected committed results only; it did not execute pytest or trigger CI.


## UTC-day anchored VWAP acceptance v1 — screened and retired (2026-12-03)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `vwap_daily_acceptance_v1` | 15m UTC-day VWAP from cumulative `vol_quote / vol_base`; cross from one side and two consecutive closes on the new side; next-open entry; exit on close back through VWAP or at UTC-day boundary; close-based 2×ATR(14) stop | **REJECTED_SCREEN** | Identical rules across BTC, ETH, SOL, BNB and XRP; no alternative anchor, hold length, extra indicator, filter, ticker override or asset exclusion |

The frozen contract is `docs/strategy_research/vwap_daily_acceptance_v1.md`; the signal family is `vwap_daily_acceptance` in `signals.py`; the config is `strategies/vwap_daily_acceptance_v1.yaml`. The local five-asset cache audit passed. The baseline artifact `results/fresh_baseline_20261202T220618Z.csv` contains 160 successful rows. Returns were deeply negative on all five instruments (mean base -94.28%, mean stress -98.15%); the exact hypothesis is retired. The review did not independently execute pytest or trigger CI.


## Normalized Ease of Movement continuation v1 — hypothesis frozen

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `normalized_eom_continuation_v1` | 15m normalized EOM = normalized midpoint displacement × normalized candle range ÷ relative quote turnover; signal when EOM crosses beyond its prior 96-bar median absolute magnitude; exit when EOM returns through zero; shared close-based 2×ATR(14) stop | **MIXED_NOT_UNIVERSAL** | One exact formula and 96-bar references across BTC, ETH, SOL, BNB and XRP; quote turnover only; no alternate normalization, filters, parameter sweeps, ticker overrides or asset exclusions |

The contract is `docs/strategy_research/normalized_eom_continuation_v1.md`. Baseline artifact `results/fresh_baseline_20261203T013621Z.csv` contains 165 successful rows. All five assets lost approximately 100% of equity, with 37,267 trades total and mean profit factor 0.387. The exact hypothesis is retired; do not tune or add filters. Funding coverage remains incomplete. The baseline artifact is preserved unchanged. The baseline commit did not include pytest output, so test passage is not asserted.


## Aroon directional persistence v1 — hypothesis frozen (2026-12-03)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `aroon_directional_persistence_v1` | 15m Aroon Up/Down over 96 completed bars; enter on oscillator cross beyond +50/-50; exit at zero-line cross; shared close-based 2×ATR(14) stop | **MIXED_NOT_UNIVERSAL** | No price-channel break/new-extreme requirement; identical rule across BTC, ETH, SOL, BNB and XRP; no ADX/DMI, EMA, volume filter, parameter sweep, ticker override or asset exclusion |

The frozen contract is `docs/strategy_research/aroon_directional_persistence_v1.md`. The signal family, YAML and deterministic tests are committed. Aroon measures recency of rolling extrema, unlike ADX/DMI's smoothed directional movement, and entry does not require price to break a rolling high/low. The owner reported 118 tests passed before the baseline; this review did not execute pytest or trigger CI. The baseline is recorded below as MIXED_NOT_UNIVERSAL. Do not change the 96-bar window, ±50 thresholds, zero-line exits or 2×ATR stop, and do not create a BNB-only variant.


## Aroon directional persistence v1 — screened (2026-12-03)

## Aroon directional persistence v1 baseline — mixed and not universal (2026-12-03)

Reviewed artifact: `results/fresh_baseline_20261203T023657Z.csv`. The full baseline contains 170 rows (34 strategy configurations × five instruments); all 170 rows completed with `status=ok`. Aroon results:

| Instrument | Base return | Max drawdown | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -22.81% | -38.42% | 207 | 0.792 | -31.84% |
| ETH | -11.86% | -29.82% | 206 | 0.925 | -22.10% |
| SOL | -33.45% | -38.85% | 201 | 0.748 | -41.03% |
| BNB | 23.31% | -20.85% | 209 | 1.177 | 8.79% |
| XRP | -40.55% | -45.25% | 204 | 0.685 | -47.41% |

Aggregate Aroon metrics: mean base return **-17.07%**, mean max drawdown **-34.64%**, mean stress return **-26.72%**, mean profit factor **0.865**, and **1027 trades** (about 205 per instrument). Only **1/5** instruments were positive at base costs and **1/5** at stress costs. BNB was the only positive instrument at both cost levels; BTC, ETH, SOL and XRP were negative at both.

Decision: **MIXED_NOT_UNIVERSAL**. This does not qualify for further validation under the common five-asset standard. Retire this exact 96-bar Aroon oscillator ±50 cross / zero-line exit hypothesis. Do not create a BNB-only strategy, change thresholds/lookback/exits/stops, add filters, exclude assets or create cosmetic variants. The BNB result is retained as historical evidence, not permission for ticker-specific rescue.

Funding coverage is incomplete: BTC 34.28% and ETH/SOL/BNB/XRP 0%. The result is therefore not fully funding-adjusted and is one historical interval, not independent forward validation. Preserve the CSV unchanged. The user reported that the local test suite passed (118 tests); this review did not independently execute tests or trigger CI.


## Bollinger compression breakout v1 — registered for baseline (2026-12-03)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `bb_compression_breakout_v1` | 15m Bollinger(20, 2); compression when band width is at/below its prior 96-bar 10th percentile; breakout close crosses outside the band within 12 bars of compression; exit on close back inside the outer band; shared close-based 2×ATR(14) stop | **IMPLEMENTED_AWAITING_LOCAL_TESTS** | Identical rules across BTC, ETH, SOL, BNB and XRP; no additional indicators, volume filters, parameter sweeps, ticker overrides or asset exclusions |

The frozen contract is `docs/strategy_research/bb_compression_breakout_v1.md`; signal family is `bb_compression_breakout` in `signals.py`; configuration is `strategies/bb_compression_breakout_v1.yaml`. The strategy uses current-bar Bollinger bands for the breakout close, but the compression threshold is prior-only and a compression event must precede the breakout. The owner reported the four targeted `bb_compression_breakout` tests passed. Reviewed artifact `results/fresh_baseline_20261203T213658Z.csv` contains 200 rows (40 strategy configurations × five instruments), all `status=ok`. The exact hypothesis is rejected below; do not tune or create asset-specific variants.


## Bollinger compression breakout v1 baseline — rejected (2026-12-04)

Reviewed artifact: `results/fresh_baseline_20261203T213658Z.csv`. The full baseline contains 200 rows (40 strategy configurations × five instruments); all 200 completed with `status=ok`. Bollinger compression breakout results:

| Instrument | Base return | Max drawdown | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -66.81% | -70.37% | 757 | 0.290 | -78.94% |
| ETH | -58.65% | -61.35% | 724 | 0.460 | -73.23% |
| SOL | -66.00% | -68.18% | 739 | 0.420 | -78.19% |
| BNB | -69.39% | -71.37% | 763 | 0.294 | -80.65% |
| XRP | -64.10% | -65.64% | 729 | 0.417 | -76.83% |

Mean base return was **-64.99%**, mean max drawdown **-67.38%**, mean stress return **-77.57%**, mean profit factor **0.374**, and total trades **3,712**. All five instruments were negative at both cost levels, with profit factors below 0.5.

Decision: **REJECTED_SCREEN**. Retire this exact Bollinger(20, 2) compression / prior 96-bar 10th-percentile / 12-bar eligibility / outer-band re-entry exit hypothesis. No parameter, entry, exit, stop or filter tuning; no asset exclusions or ticker-specific rescue. Preserve the artifact unchanged. Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), and this is one historical interval rather than independent forward validation. The owner reported the four targeted Bollinger tests passed; this review did not independently run the full test suite, execute a backtest or trigger CI.


## Auction effort-result acceptance v1 — screened and rejected (2026-12-04)

The clean artifact `results/fresh_baseline_20261204T101754Z.csv` contains 175 successful rows (35 strategy configurations × five instruments), including all five auction rows. Results were BTC -20.42%, ETH -0.12%, SOL -27.67%, BNB -16.62% and XRP -9.54% at base costs; stress returns were -29.39%, -11.33%, -35.87%, -24.67% and -18.50%. Mean base return was -14.88%, mean stress return -23.95%, mean max drawdown -27.70%, and total trades were 940. **Decision: `REJECTED_SCREEN`.** No instrument was positive at base costs; do not tune this exact profile/acceptance/effort/result hypothesis or add ticker-specific rescue.


## LSR-02 — prior-range sweep reclaim trend continuation v1 (2026-12-05)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `lsr02_prior_range_sweep_reclaim_v1` | LSR-01 4H regime and 1H retest; during the one-hour retest window, sweep the prior 8 completed 15m-bar low/high (excluding current), reclaim beyond it, and close in the outer 40% of the candle; LSR-01 5m trigger, stop, 3R target and portfolio execution | **MIXED_NOT_UNIVERSAL — RETIRED** | Same rule across BTC, ETH, SOL, BNB and XRP; no lookback/close-location sweep, ticker overrides, asset exclusions or post-result tuning |

LSR-02 changes only the 15m event definition that was the main attrition point in LSR-01. It replaces delayed 2L/2R 15m swing pivots and same-color candle confirmation with a causal prior-8-bar rolling range sweep/reclaim and a 60% directional close-location threshold. The current candle is excluded from its own reference. Full contract: `docs/strategy_research/lsr02_prior_range_sweep_reclaim_v1.md`. Dedicated engine and runner: `lsr02.py`, `tools/run_lsr02_baseline.py`. LSR-01 remains unchanged and all its artifacts are preserved.

The owner reported 3 focused LSR-02 tests passed and the full suite passed (467 tests). Baseline artifact: `results/lsr02_baseline_20261205T043057Z.csv` (5/5 successful). Results: BTC -2.61% base / -2.84% stress, ETH -1.42% / -1.53%, SOL +4.37% / +4.39%, BNB -0.67% / -0.82%, XRP -4.18% / -4.35%. Mean base return **-0.90%**, mean stress return **-1.03%**, mean max drawdown **-3.27%**, 16 trades and 16 signals; only SOL was positive. The two SOL trades are too small a sample to establish a repeatable edge. Decision: **MIXED_NOT_UNIVERSAL — RETIRED**. Do not tune the range lookback, close-location threshold, trigger, stop, target or filters; do not create a SOL-only variant or exclude losing assets.

LSR-02 generated 16 trades, compared with 14 for LSR-01 and 197 for LSR-03. Its lower activity than LSR-03 is not itself an improvement; it is close to LSR-01's original low trade count. Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), so results are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the CSV unchanged. The owner reported test passage; this review did not independently execute tests or backtests and did not trigger CI.


## LSR-03 — 15m change-of-character trend continuation v1 (2026-12-05)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `lsr03_15m_choch_trend_continuation_v1` | LSR-01 4H regime and 1H retest; during the one-hour retest window, completed 15m close breaks the latest already-confirmed opposing 2L/2R swing pivot; no sweep/reclaim required; LSR-01 5m trigger and portfolio simulator, with CHoCH-candle extreme as stop anchor | **MIXED_NOT_UNIVERSAL — RETIRED** | Same rule across BTC, ETH, SOL, BNB and XRP; no parameter sweep, ticker overrides, asset exclusions or post-result tuning |

LSR-03 is a distinct no-sweep structure-break hypothesis. Bullish CHoCH is a 15m close strictly above the latest causally confirmed 15m swing high during a valid bullish 1H retest/4H regime; bearish CHoCH is the mirror below the latest confirmed swing low. No wick sweep, reclaim or candle-color condition is required. The 5m trigger remains unchanged. Because there is no sweep extreme, the stop anchor is the CHoCH candle low (long) or high (short), with the existing 0.25 × 5m ATR buffer. Specification: `docs/strategy_research/lsr03_15m_choch_trend_continuation_v1.md`; engine/runner: `lsr03.py`, `tools/run_lsr03_baseline.py`. LSR-01/02 remain unchanged.

The owner reported 3 focused LSR-03 tests passed and the full suite passed (467 tests). Baseline artifact: `results/lsr03_baseline_20261205T041848Z.csv` (5/5 successful). Results: BTC +13.57% base / +9.61% stress, ETH -25.53% / -26.71%, SOL -0.64% / -4.89%, BNB -1.14% / -1.85%, XRP -18.57% / -19.60%. Mean base return **-6.46%**, mean stress return **-8.69%**, mean max drawdown **-16.49%**, 197 trades and 226 signals; only BTC was positive. Decision: **MIXED_NOT_UNIVERSAL — RETIRED**. Do not tune, create a BTC-only variant, exclude assets or make cosmetic CHoCH/pivot/trigger/stop changes. The stronger BTC result is retained as evidence, not permission for ticker-specific rescue.

Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), so returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the result artifact unchanged. The owner reported test passage; this review did not independently execute tests or backtests and did not trigger CI.


## RSI regime-break / MACD impulse v1 — frozen and implemented (2026-12-05)

| Strategy | Frozen rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `rsi_macd_impulse_v1` | 1H EMA(50/200) directional regime; 15m RSI(14) crosses 55/45 with MACD(12,26,9) histogram on the matching side of zero and expanding; exit on RSI 50 regime loss or histogram sign loss; 2.5 × ATR(14) close-based protective stop | **IMPLEMENTED_AWAITING_LOCAL_TESTS** | One exact rule across BTC, ETH, SOL, BNB and XRP; no parameter sweep, ticker override, asset exclusion or post-result tuning |

This hypothesis makes the RSI regime transition the entry trigger and uses MACD histogram direction/expansion as confirmation. It does not use the LSR sweep/reclaim/CHoCH structure, 1H retest gating, EMA50 price reclaim, or the earlier MTF EMA/RSI/MACD consensus entry variants. Full frozen contract: `docs/strategy_research/rsi_macd_impulse_v1.md`; implementation: `signals.py`; configuration: `strategies/rsi_macd_impulse_v1.yaml`; deterministic tests: `tests/test_rsi_macd_impulse.py`.

The configuration uses the standard 1H/15m pair and is included automatically by `python tools/fresh_baseline.py`. The owner must run the targeted tests and full suite locally before running the standard five-asset baseline. No tests or backtest have been run or claimed by this review, and no CI was triggered. Preserve the resulting artifact unchanged and classify the exact hypothesis from all five assets and base/stress results; do not tune or rescue it after inspection.
