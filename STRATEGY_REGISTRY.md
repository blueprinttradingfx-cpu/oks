# Strategy registry

Purpose: prevent repeated exploration of the same failed hypothesis and keep every strategy's status explicit.

The clean baseline has been run with the current engine and reviewed. Historical results remain in the repository as provenance; they are not silently mixed with the new baseline.

## Status definitions

- **PENDING_BASELINE** — not yet scored under the clean cross-asset protocol.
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


## Next registered hypothesis: trend pullback continuation v1

| Strategy | Rules | Status | Anti-overfitting constraints |
|---|---|---|---|
| `trend_pullback_v1` | 15m EMA(20/50) local trend; 1H EMA(50/200) regime; enter only on a close reclaim of EMA20 after a pullback; exit on close crossing EMA50 or higher-timeframe regime invalidation; next-bar-open execution | **PENDING_BASELINE** | One fixed YAML for BTC, ETH, SOL, BNB and XRP; no parameter sweep, volume/volatility filter, profit lock, time stop, per-ticker override or performance-based asset exclusion |

This is a different entry hypothesis from EMA crossover (pullback reclaim rather than holding a fast/slow EMA state) and from Donchian breakout (no new high/low trigger). It is not assumed to have an edge. The first clean baseline CSV predates this strategy and therefore does not score it.

After the implementation is tested locally, rerun the full unchanged baseline command:

    python -m pytest -q tests/test_engine.py
    python tools/fresh_baseline.py

The next baseline should contain 130 rows (26 strategy YAMLs × five instruments) if every run completes. Keep the original 125-row artifact unchanged. Classify trend_pullback_v1 only after reviewing all five asset rows and the same base/stress costs. Do not tune or rerun with modified parameters to improve its result.

## New strategy admission rule

A new strategy must express a materially different market hypothesis—not just a new parameterization of a registered weak family. It must use the same rules across all eligible instruments. Its hypothesis, rules, evaluation period, universe and cost assumptions must be documented before results are inspected.