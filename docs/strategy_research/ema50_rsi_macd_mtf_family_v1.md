# EMA50 + RSI + MACD multi-timeframe strategy family v1

## Status

**ENGINE INTEGRATED — EXIT CONTRACT FROZEN — FULL SUITE PASSED (432 TESTS, USER-REPORTED 2026-12-05) — MATRIX RUNNER COMMITTED; BACKTEST NOT YET RUN**

This document defines a reusable, bidirectional strategy family built around EMA(50), Wilder RSI(14), and MACD(12,26,9), with at least two completed timeframes. It defines eight core entry variants and four optional single-filter overlays. The initial research matrix is 24 frozen candidates: eight core variants across two timeframe pairs, plus four one-filter ablations on the primary core variant across those same pairs. No performance is implied.

This family is not a revival of a fast/slow EMA crossover. EMA(50) is a directional price-location regime anchor; RSI and MACD provide independent momentum confirmation and/or trigger timing.

## Research principles

- Same exact parameters and directional symmetry for longs and shorts.
- No ticker-specific filters, parameter sweeps, asset exclusions, date selection or result-driven tuning.
- Only completed candles may contribute to signals. Higher-timeframe candles become available only after their close.
- Signals are decided at the execution candle close and filled at the next execution candle open.
- Do not count a signal on the same candle that first completes the higher-timeframe candle.
- One position maximum, no pyramiding, no averaging down/up.
- Freeze all candidate definitions before implementation and testing.
- Preserve every result, including failed candidates. No rescue variants after observing results.
- The first screen is a family exploration, not proof of an edge. Correct for multiple comparisons and reserve a later untouched forward interval.

## Shared indicators and formulas

Calculate independently on both selected timeframes:

- EMA(50): standard close EMA, `adjust=False`, minimum 50 observations.
- RSI(14): Wilder smoothing; neutral value 50 when average gain and loss are both zero.
- MACD(12,26,9): EMA(12) minus EMA(26); signal is EMA(9) of MACD; histogram is MACD minus signal.
- ATR(14): Wilder-smoothed true range. ATR is mandatory for the common protective stop, not a mandatory entry filter.

Use completed OHLCV candles only. Indicator warm-up is at least the maximum required lookback plus sufficient EMA stabilization; no trades are allowed while any required input is undefined.

### Directional states

A timeframe is bullish when all stated bullish conditions are true; bearish conditions are exact mirrors.

- EMA bullish: close > EMA50. EMA bearish: close < EMA50. Equality is neutral.
- RSI bullish: RSI > 50. RSI bearish: RSI < 50. Equality is neutral.
- MACD bullish momentum: MACD line > 0 AND histogram > 0.
- MACD bearish momentum: MACD line < 0 AND histogram < 0.
- MACD bullish signal-line trigger: MACD line crosses from at/below signal to above signal.
- MACD bearish signal-line trigger: MACD line crosses from at/above signal to below signal.
- MACD bullish zero-line trigger: MACD line crosses from at/below zero to above zero.
- MACD bearish zero-line trigger: MACD line crosses from at/above zero to below zero.

A cross is evaluated only on the completed candle. It cannot be reused after its candle.

## Timeframe pairs

The first matrix contains two timeframe pairs, using existing cache intervals:

1. **Pair A: 1H bias / 15m entry** — 1H is the higher timeframe; 15m is the execution/entry timeframe.
2. **Pair B: 15m bias / 5m entry** — 15m is the higher timeframe; 5m is the execution/entry timeframe.

The same rules and numerical indicator periods apply to both pairs. The execution timeframe is the lower timeframe in the pair. Higher-timeframe values are aligned by candle close time, never by candle open label. No third timeframe is required for v1.

## Core variants

Every variant supports both long and short sides. A long rule is mirrored exactly for a short.

### MTF-A — Full directional consensus

Higher timeframe:
- Long bias: close > EMA50, RSI > 50, MACD line > 0 and histogram > 0.
- Short bias: close < EMA50, RSI < 50, MACD line < 0 and histogram < 0.

Entry timeframe:
- Long entry when RSI > 50 and MACD line > 0 and histogram > 0.
- Short entry when RSI < 50 and MACD line < 0 and histogram < 0.

Enter only on the first completed entry-timeframe candle that changes the combined state from not-aligned to aligned. Do not emit repeated entries while the same alignment remains active.

### MTF-B — EMA regime plus dual-timeframe MACD

Higher timeframe:
- Long bias: close > EMA50 and MACD line > 0 and histogram > 0.
- Short bias: close < EMA50 and MACD line < 0 and histogram < 0.
- Higher-timeframe RSI is calculated but not used.

Entry timeframe:
- RSI and MACD line/histogram must all agree with direction as in MTF-A.
- Entry is the first completed candle on which all conditions align.

This isolates whether the higher-timeframe RSI gate adds value.

### MTF-C — EMA/RSI regime plus lower-timeframe MACD

Higher timeframe:
- Long bias: close > EMA50 and RSI > 50.
- Short bias: close < EMA50 and RSI < 50.
- Higher-timeframe MACD is calculated but not used.

Entry timeframe:
- RSI > 50 and MACD line > 0 and histogram > 0 for long.
- RSI < 50 and MACD line < 0 and histogram < 0 for short.
- Entry is the first completed candle on which all conditions align.

This isolates the contribution of higher-timeframe MACD confirmation.

### MTF-D — EMA-only higher-timeframe bias

Higher timeframe:
- Long bias: close > EMA50.
- Short bias: close < EMA50.
- Higher-timeframe RSI and MACD are calculated but not used.

Entry timeframe:
- RSI and MACD line/histogram must all agree with direction as in MTF-A.
- Entry is the first completed candle on which all conditions align.

This is the least restrictive core baseline and measures whether higher-timeframe EMA location alone is a useful regime gate.

### MTF-E — Higher-timeframe consensus plus MACD zero-line trigger

Higher timeframe: full MTF-A consensus.

Entry timeframe:
- Long: RSI > 50 and MACD line crosses above zero.
- Short: RSI < 50 and MACD line crosses below zero.
- Histogram sign is reported but is not an additional gate; the zero-line cross itself is the MACD trigger.
- Each cross can trigger only once.

### MTF-F — Higher-timeframe consensus plus MACD signal-line trigger

Higher timeframe: full MTF-A consensus.

Entry timeframe:
- Long: RSI > 50 and MACD line crosses above its signal line.
- Short: RSI < 50 and MACD line crosses below its signal line.
- MACD line must also be on the correct side of zero at the signal candle close.
- Each cross can trigger only once.

### MTF-G — Higher-timeframe consensus plus EMA50 reclaim

Higher timeframe: full MTF-A consensus.

Entry timeframe:
- Long: previous close <= entry-timeframe EMA50, current close > EMA50, RSI > 50, MACD line > 0 and histogram > 0.
- Short: previous close >= EMA50, current close < EMA50, RSI < 50, MACD line < 0 and histogram < 0.
- The reclaim cross is the entry trigger; no repeated entry while price remains on the same side.

### MTF-H — Higher-timeframe consensus plus EMA50 pullback/rejection

Higher timeframe: full MTF-A consensus.

Entry timeframe:
- Calculate ATR(14) on the entry timeframe.
- Long: candle low reaches or passes the EMA50, candle closes above EMA50, RSI > 50, MACD line > 0 and histogram > 0.
- Short: candle high reaches or passes EMA50, candle closes below EMA50, RSI < 50, MACD line < 0 and histogram < 0.
- To avoid treating distant candles as retests, the candle's EMA50 distance at its extreme must be no more than 0.25 × ATR(14).
- Entry is the first qualifying rejection candle; no repeated entry from the same continuous touch event.

## Common exit and risk contract

Apply the same exit model to every core and filter variant so the comparison isolates entry logic.

- Initial protective stop: 2.0 × entry-timeframe ATR(14), measured at the signal candle close.
- Long stop reference: signal close − 2 × ATR. Short stop reference: signal close + 2 × ATR.
- Engine execution convention: signal at candle close, fill at next candle open; stop decisions are evaluated using the existing engine's documented close-based stop layer and fill at the next open. Do not represent this as intrabar stop execution.
- Exit on the first completed entry-timeframe candle where either (a) RSI crosses back through 50 against the position, or (b) MACD histogram changes sign against the position, or (c) the higher-timeframe EMA regime becomes invalid (close at/below EMA50 for longs; close at/above EMA50 for shorts).
- Opposite-side entry is not allowed until the existing position has exited and a fresh valid entry trigger occurs.
- No fixed profit target, trailing stop, breakeven, partial exit, time exit, pyramiding or re-entry on a still-active trigger in v1.
- If the common engine exit layer cannot implement the stated stateful exit/stop semantics exactly, extend it with deterministic tests before running any baseline; do not approximate silently.

## Optional single-filter overlays

These are separate ablation candidates applied to MTF-A only. They are not mixed into the other core variants in the initial matrix. Use the same threshold on both timeframe pairs and all assets.

### MTF-A-ADX — ADX/DMI trend-strength gate

On the higher timeframe, require ADX(14) >= 20 and directional movement to agree:
- Long: +DI > -DI.
- Short: -DI > +DI.

ADX does not define direction by itself. No ADX slope or crossover requirement.

### MTF-A-ATR — ATR activity-regime gate

On the entry timeframe, compute ATR(14) / close and its rolling percentile rank over the prior 96 completed entry-timeframe candles (exclude the current candle from the reference distribution). Require percentile rank between 20 and 80 inclusive. This tests avoidance of both unusually compressed and unusually volatile conditions. ATR(14) remains the common stop-distance measure regardless of this filter.

### MTF-A-VOL — Relative-volume gate

On the entry timeframe, require current volume >= 1.20 × mean volume of the prior 20 completed candles (exclude current candle from the average). Use OKX contract volume consistently; reject missing, negative or non-finite volume rather than substituting zero. No quote-volume fallback in v1.

### MTF-A-CCI — CCI momentum agreement

On both timeframes, calculate standard CCI(20) using typical price (H+L+C)/3 and mean deviation. Require CCI > 0 on both timeframes for longs and CCI < 0 on both timeframes for shorts. CCI is a directional confirmation, not an overbought/oversold reversal trigger.

## Frozen initial research matrix

The first matrix is exactly 24 candidate runs:

- Eight core variants (MTF-A through MTF-H) × two timeframe pairs = 16.
- Four optional single-filter variants (MTF-A-ADX, MTF-A-ATR, MTF-A-VOL, MTF-A-CCI) × two timeframe pairs = 8.

No pairwise or multi-filter combinations in v1. No parameter sweeps. Do not add variants after seeing results. If the matrix is too large for a single baseline, run it in predeclared batches while retaining the complete frozen list and fixed evaluation window.

## Evaluation protocol and acceptance

- Use the repository's standard frozen baseline window, warm-up, equity, leverage, fee, slippage and funding settings; do not alter the baseline protocol for this family.
- Use all five standard instruments when the required data exists: BTC, ETH, SOL, BNB and XRP. If a required cache is missing, mark that instrument/variant pending and do not count it as a failure or silently replace it with another asset.
- Report base and stress costs, funding coverage, drawdown, Sharpe, Sortino, trade count, profit factor, win rate, average R/return, and month-by-month consistency where supported.
- Missing funding must not be treated as zero. Use the repository's established funding policy and label incomplete funding clearly.
- The 24-run matrix creates multiple-comparison risk. Do not select a winner solely by maximum historical return. Prefer robust cross-asset behaviour, tolerable drawdown, cost resilience, sufficient trades and consistency; any promising candidate still requires an untouched forward interval and paper validation.
- Rejection means retire the exact tested rule. Do not rescue it with thresholds, timeframe changes, ticker-specific exceptions or post-result filter combinations.

## Implementation sequence

1. Implement and test shared EMA50, RSI14, MACD12/26/9, ATR14 and CCI20 calculations only where not already available.
2. Implement one generic, causal MTF alignment layer that makes higher-timeframe values visible only after their close.
3. Implement MTF-A through MTF-H as explicit named variants, with shared mirrored long/short logic.
4. Implement the four optional single-filter overlays.
5. Add deterministic tests for indicator formulas, completed-candle alignment, first-alignment entry, cross triggers, EMA reclaim/retest, volume lookback exclusion, ADX/DI direction, ATR percentile exclusion, CCI sign, exits, stop handling and no repeated entries.
6. Validate config and data requirements. A missing volume column must fail only the volume variant; missing core OHLC must fail the affected run.
7. Run targeted tests, then the full suite locally. Do not trigger CI.
8. Run the frozen 24-candidate matrix only after tests pass. Preserve artifacts unchanged.

## Explicit non-goals

- No EMA fast/slow crossover variants.
- No RSI oversold/overbought mean-reversion variants.
- No MACD-only single-timeframe strategies.
- No stochastic or Williams %R substitutions.
- No asset-specific thresholds or asset exclusions.
- No hyperparameter search or optimization.
- No parameter changes after inspecting results.


## Implementation progress (2026-12-04)

The standalone module `mtf_ema_rsi_macd.py` now implements:
- EMA50, Wilder RSI14, MACD(12,26,9), Wilder ATR14, CCI20 and ADX/DMI14 calculations.
- A completed-candle as-of alignment layer for higher-timeframe data.
- MTF-A through MTF-H and the four optional single-filter overlays.
- Pair selection through explicit higher/entry timeframe minute arguments; supported initial pairs are 1H/15m and 15m/5m.
- Input validation for UTC timestamps, candle continuity, OHLC integrity, variant/overlay names and volume requirements.

The module emits causal entry events and indicator diagnostics only. It is not yet wired into the shared strategy configuration, position state machine, common ATR stop/exit model, portfolio simulator or the 24-run research runner. Do not start the matrix until that integration is complete and the full local test suite passes.

A focused test file, `tests/test_mtf_ema_rsi_macd.py`, covers indicator warm-up, higher-timeframe close availability, all eight core variants, all four overlays, volume fail-closed behaviour, and input validation. These tests have been committed but have **not** been executed in the local environment by the assistant. User-reported local test results are still required.


## Shared-engine integration progress (2026-12-04)

The family is now wired into `strategy_engine.validate_config`, `build_signals`, `build_positions`, and the existing shared simulator path. Config validation restricts the family to the two frozen timeframe pairs (1H/15m and 15m/5m), the eight named variants, and zero or one optional overlay. Entry events are converted to persistent long/short targets with higher-timeframe bias loss and opposite-side entry handling; the existing common exit layer is applied without adding a family-specific target. The engine preserves candle-open indexing for execution while the signal builder computes decisions using completed-candle timestamps. Integration tests have been added; user-reported focused and full-suite test results are still pending. Do not run the candidate matrix until those tests pass.


## Exit-contract correction (2026-12-05)

A review after the initial full-suite pass found that the first shared-engine integration did not yet implement the frozen exit contract exactly. The previous target state closed positions when the full selected higher-timeframe entry bias weakened, rather than only on the specified exits. This was corrected before any candidate backtests:

- Long exits: entry-timeframe RSI(14) crosses below 50, entry-timeframe MACD histogram crosses below zero, or the latest completed higher-timeframe close is at/below its EMA50.
- Short exits: exact mirrored conditions.
- Weakening of a variant's full higher-timeframe RSI/MACD entry bias alone does not close an open position while the higher-timeframe EMA50 regime remains valid.
- A fresh opposite-side entry can occur only on a later decision candle after the prior position has exited; no same-candle reversal.
- MTF configurations now require ATR(14) and a fixed 2.0× ATR protective stop. Trailing, time and giveback exits are rejected for this v1 family.
- The shared engine still evaluates the stop on completed candle closes and fills at the next bar open; this is not an intrabar stop simulation.

Direct-main commits:
- `05b443a` — explicit MTF exit events and position state machine.
- `7b97c52` — shared-engine integration and frozen exit/stop config validation.
- `7b1a870` — regression coverage for directional exits and config contract.
- `6322d0a` — correction to the fresh-opposite-entry regression expectation.

The earlier `428 passed` result predates these exit-contract changes. The corrected implementation has since passed the focused MTF tests (23 passed) and the complete suite (432 passed in 45.02s, user-reported 2026-12-05).


## Matrix runner and validation status (2026-12-05)

The frozen matrix runner is committed at `tools/run_mtf_ema_rsi_macd_matrix.py`, with data-free contract tests in `tests/test_mtf_ema_rsi_macd_matrix_runner.py`. It runs the exact 24 candidates above through the shared engine and preserves successful rows and failures in a new timestamped CSV. It does not sweep parameters or select a winner.

Direct-main commits: `897735f` (matrix runner), `5360c5f` (runner contract tests), and `674a2b3` (this documentation update).

User-reported validation after the exit-contract correction: focused MTF tests passed (23 passed); the complete suite passed (432 passed in 45.02s). The runner's new contract tests have not yet been executed.

Run from the repository root after pulling:

```bash
python -m pytest -q tests/test_mtf_ema_rsi_macd_matrix_runner.py
python tools/run_mtf_ema_rsi_macd_matrix.py
```

Default evaluation protocol:
- Window: 2026-03-02 inclusive to 2026-11-27 exclusive; 60 calendar days of warm-up.
- Default assets: BTC, SOL, BNB and XRP. ETH is intentionally omitted until its 5m cache is restored; it is pending, not rejected.
- Base costs: 5bp fee + 2bp slippage per side; stress: 5bp fee + 5bp slippage per side.
- Equity: $10,000; 100% equity fraction; 1x leverage; no margin/liquidation proxy.
- Funding: `cached_when_available`; cached settlements are applied where present. Missing funding is not imputed, and coverage is reported.
- All candidates use identical shared-engine execution, stateful exits and 2× ATR stop assumptions.

The runner reports base/stress return and drawdown, Sharpe, Sortino, trades, win rate, profit factor, average trade return, average holding bars, exposure, fees, funding, funding coverage and positive-month count. Average R per trade is not currently reported by the shared engine and must not be inferred from average trade return.

Default output is a new timestamped CSV under `results/`. Every failed candidate/asset run is retained as a failure row and causes a non-zero exit code. Investigate data or engine failures before interpreting performance; never delete or overwrite previous artifacts.
