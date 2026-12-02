# Strategy registry

Purpose: prevent repeated exploration of the same failed hypothesis and keep every strategy's status explicit.

The clean baseline is being regenerated with the current engine. Historical results remain in the repository as provenance; they are not silently mixed with the new baseline.

## Status definitions

- **PENDING_BASELINE** — not yet scored under the clean cross-asset protocol.
- **HISTORICALLY_WEAK** — prior research was materially negative or failed robustness/cost checks; do not recreate the same signal hypothesis as a new strategy.
- **HISTORICALLY_PROMISING_UNCONFIRMED** — prior result was positive in at least one study but had major selection, sample, or cross-asset limitations; not an approved strategy.
- **REJECTED** — clean baseline confirms failure under the predeclared protocol.
- **RETAIN_FOR_FURTHER_VALIDATION** — survives the clean baseline without per-ticker tuning; still requires untouched forward and paper validation.
- **SUPERSEDED** — replaced by a methodologically corrected run or engine version; retain only as historical evidence.

## Existing strategy families: prior evidence

These classifications are provisional historical labels. The clean baseline will add a fresh outcome and may confirm or revise the status, but it must not erase the prior record.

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

## Clean baseline outcome

The first clean cross-asset baseline is **PENDING** until the baseline runner has been run locally and its CSV reviewed.

Baseline protocol:
- Every YAML file recursively under `strategies/`, including original starters, no-flat starters, signal-family variants and giveback variants.
- BTC, ETH, SOL, BNB and XRP datasets, with one fixed shared test interval: 2026-03-02 inclusive to 2026-11-27 exclusive.
- 60 calendar days of indicator warm-up; warm-up is not scored.
- Signal-family parameters remain unchanged. All strategies use the same $10,000 starting equity, 100% equity allocation, 1x leverage, long/short execution mode as authored, no funding-time forced flat, cached funding when available with zero fallback, and the same 5 bp fee + 2 bp slippage per side for base plus 5 bp + 5 bp per side for stress. Margin proxies are disabled because the baseline is unlevered.
- Base configured costs and a common 5 bp fee + 5 bp slippage per side stress.
- Actual cached funding is used only where available; coverage must be inspected, and missing funding is never fabricated.
- Every asset/strategy failure is retained as a failed row, not silently skipped.
- No optimization, per-asset override, asset exclusion by performance, or cherry-picked period.

Command:

    python tools/fresh_baseline.py

Expected output: a new timestamped results/fresh_baseline_<UTC timestamp>.csv. Historical result files are retained.

## New strategy admission rule

A new strategy must express a materially different market hypothesis—not just a new parameterization of a registered weak family. It must use the same rules across all eligible instruments. Its hypothesis, rules, evaluation period, universe and cost assumptions must be documented before results are inspected.