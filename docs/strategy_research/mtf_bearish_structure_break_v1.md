# MTF bearish structure-break v1

## Status

**HYPOTHESIS_FROZEN — 401 TESTS PASSING; FOUR-ASSET INTEGRATION AUDIT PASSED; COST-STRESS SCREEN PENDING**

This is a two-sided, three-timeframe continuation hypothesis based on the owner's chart concept. The signal-generation and standalone execution modules are implemented. Their focused deterministic test files pass (20 tests), and the user-reported full repository suite passes (401 tests). The four-asset integration audit passed locally on BTC, SOL, BNB and XRP (77,760 scored 5m bars each), with no open positions or pending entries at the end of the window. Funding coverage remains incomplete: BTC 277/810 (34.2%); SOL, BNB and XRP 0/810. A cost-stress screening report has been added to the audit runner, but its local output is pending. This runner reports funding coverage but does not charge funding or apply portfolio sizing, so it is not a profitability backtest. The repository has 5m, 15m and 1H cache files. ETH 5m is currently missing and is explicitly excluded from this candidate's initial implementation and baseline. Initial scope is BTC, SOL, BNB and XRP only; ETH remains pending until its 5m cache is available.

## Four-asset screening outcome

**Decision: REJECTED — preliminary four-asset cost-stress screen (2026-12-04).**

The user-reported local run completed the full repository suite (401 passed in 39.52s) and the MTF signal-to-execution audit (four assets passed). Screening metrics below use the runner's sequential-trade compounding convention and exclude funding charges, intratrade marked-to-market equity, liquidation modeling and portfolio position sizing. They are diagnostics, not a full portfolio backtest.

| Asset | Long / short signals | Closed trades | Wins | Profit factor | Average R | Base return | Stress return | Funding coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BTC-USDT-SWAP | 45 / 42 | 85 | 19 | 0.52 | -0.55 | -13.2% | -15.8% | 34.2% |
| SOL-USDT-SWAP | 37 / 49 | 82 | 22 | 1.08 | -0.19 | +2.4% | -6.5% | 0.0% |
| BNB-USDT-SWAP | 39 / 55 | 85 | 17 | 0.45 | -0.60 | -18.5% | -22.5% | 0.0% |
| XRP-USDT-SWAP | 37 / 61 | 96 | 16 | 0.57 | -0.58 | -22.0% | -26.8% | 0.0% |

Base costs are 5bp fee plus 2bp slippage per side. Stress costs are 5bp fee plus 5bp slippage per side. Funding is reported for coverage only and is not charged by this runner.

The candidate is rejected without parameter tuning, ticker-specific filters, asset exclusions or other post-result rescue. Three assets have profit factors below 1 and materially negative base returns. SOL's +2.4% base screen turns to -6.5% under stress; its average R is also negative. Average R is negative on all four assets. This is insufficient evidence of a robust cross-asset edge.

ETH remains pending because its 5m cache is unavailable. Its absence is not counted as a strategy failure, and this four-asset rejection is not a five-asset evaluation. Preserve the existing code, tests and audit artifacts as historical research evidence. Do not promote this candidate to the standard baseline or spend further work tuning it. A later ETH data restoration does not automatically reopen the rejected hypothesis; any reconsideration must be explicitly justified as a new research decision.

## Hypothesis

A directional 1H regime and 15m directional momentum/structure confirmation create a setup. A subsequent 5m market-structure break in the same direction provides the entry. Hand-drawn trendlines are replaced by causally confirmed swing pivots to make the trigger deterministic and reproducible.

This is a multi-timeframe gated structure-continuation setup with 5m execution. It must not be presented as a proven edge.

## Frozen rules

### Timeframes and indicators

- Execution timeframe: 5m.
- Confirmation timeframe: 15m.
- Regime timeframe: 1H.
- EMA: 50-period EMA of 1H close.
- MACD: conventional 12/26/9 EMA MACD, calculated independently on completed 15m and 5m candles.
- RSI: Wilder RSI(14) on completed 5m closes.
- ATR: Wilder ATR(14) on completed 5m OHLC.

All indicators use completed candles only. Higher-timeframe values are forward-aligned only after the corresponding candle has closed. No lookahead or use of unfinished candles is permitted.

### Objective market structure

Use a fixed 2-left / 2-right pivot definition on each timeframe:

- Confirmed swing low at candle i when its low is strictly lower than the lows of candles i-2, i-1, i+1 and i+2.
- Confirmed swing high at candle i when its high is strictly higher than the highs of candles i-2, i-1, i+1 and i+2.
- A pivot becomes available only after candle i+2 has closed.
- Equal-price ties do not qualify as pivots.
- A bearish structure break occurs when a completed candle closes strictly below the latest available confirmed swing low, and the immediately preceding completed candle closed at or above that same level. A bullish structure break is the mirror: a completed candle closes strictly above the latest available confirmed swing high, and the immediately preceding completed candle closed at or below that same level.
- A pivot level can only be broken after its confirmation time. No retrospective pivot availability.

### 1H directional regime

- Bearish when the latest completed 1H close is strictly below EMA(50).
- Bullish when the latest completed 1H close is strictly above EMA(50).
- If close equals EMA(50), neither regime is active and no new setup is permitted.

### 15m directional setup

A bearish 15m setup event occurs when all are true on the same completed 15m candle:

1. Latest completed 1H regime is bearish.
2. 15m MACD line is below zero.
3. 15m MACD histogram is below zero.
4. The 15m candle confirms a bearish structure break.

A bullish 15m setup event is the exact mirror:

1. Latest completed 1H regime is bullish.
2. 15m MACD line is above zero.
3. 15m MACD histogram is above zero.
4. The 15m candle confirms a bullish structure break.

Each setup event is valid for the next three completed 5m candles after that 15m candle closes (15 minutes). It is cancelled sooner if the 1H regime no longer agrees with its direction, or if either 15m MACD condition no longer agrees with its direction. At most one 5m entry may be taken from each setup event.

### 5m directional entry

After a valid bearish 15m setup exists, enter short when a completed 5m candle satisfies all of:

1. It confirms a fresh bearish 5m structure break.
2. 5m MACD histogram is below zero.
3. 5m RSI(14) is below 50.

After a valid bullish 15m setup exists, enter long when a completed 5m candle satisfies all of:

1. It confirms a fresh bullish 5m structure break.
2. 5m MACD histogram is above zero.
3. 5m RSI(14) is above 50.

The entry is at the next 5m candle open. A 5m structure break that occurred before its matching 15m setup became valid cannot be reused. Long and short positions are mutually exclusive; only one position may be open at a time.

### Stop and target

- Initial stop distance reference: 2 × 5m ATR(14), measured on the 5m signal candle close.
- For a short, stop price = signal candle close + 2 × ATR(14). Enter only if actual entry price is below the stop.
- For a long, stop price = signal candle close − 2 × ATR(14). Enter only if actual entry price is above the stop.
- Initial risk R is the absolute distance between actual entry fill and stop price.
- Short take-profit = actual entry fill price − 3 × R.
- Long take-profit = actual entry fill price + 3 × R.
- No trailing stop, breakeven adjustment, partial exit, time exit, re-entry, pyramiding or scaling.
- One position maximum.

Stop and target are price-level orders evaluated against 5m candle OHLC after entry. If both stop and target are touched within the same 5m candle and intrabar order is unknowable, assume the stop was hit first (conservative sequencing). A gap through the stop fills at the candle open, with configured adverse slippage and fees. A gap through the target fills at the target price, subject to the same configured execution-cost model. The implementation must document exact fill accounting and test gap/touch cases.

### Position lifecycle

- Both long and short signals are allowed.
- A long setup cannot trigger a short entry, and a short setup cannot trigger a long entry.
- A consumed 15m setup cannot generate another entry.
- No new entry while a position is open.
- After exit, wait for a new 15m setup event; do not reuse the old setup.

## Data and alignment requirements

- Need continuous 5m OHLCV caches for BTC, SOL, BNB and XRP covering the same scored interval as the standard baseline plus sufficient warm-up. ETH is excluded temporarily because its 5m cache is missing; do not treat its absence as a strategy failure.
- Need corresponding 15m and 1H data for BTC, SOL, BNB and XRP. ETH 15m/1H files do not compensate for its missing 5m execution data.
- Validate duplicate/missing/misaligned timestamps, UTC alignment, candle confirmation status and OHLC integrity.
- 5m, 15m and 1H bars must be aligned to UTC epoch boundaries. A higher-timeframe bar is available only after its end time.
- Funding coverage and cost assumptions must be reported under the existing universal baseline protocol.

## Implementation gate

Do not add a strategy YAML to the standard baseline until all of the following exist:

1. Verified 5m, 15m and 1H data coverage for BTC, SOL, BNB and XRP, with timestamp and OHLC integrity audits. ETH remains explicitly pending.
2. A causal multi-timeframe alignment layer that exposes only completed 15m/1H bars to 5m decisions.
3. Intrabar stop/target execution with conservative same-candle ambiguity handling.
4. Deterministic unit tests for pivot confirmation, structure-break timing, timeframe alignment, setup expiry, one-entry-per-setup, ATR stop, 3R target, gaps and same-bar stop/target touches.
5. Full existing test suite passes locally without CI.

After the implementation gate, run a clearly labelled four-asset baseline (BTC, SOL, BNB and XRP) using the same evaluation interval and execution assumptions as the other candidates. Do not compare it directly with five-asset strategy averages without noting the different universe. Add ETH only after its 5m cache is restored and rerun all five assets. No parameter sweeps, ticker-specific exceptions, asset exclusions or post-result rescue. Preserve artifacts unchanged. A positive historical screen is not approval; funding completeness, an untouched forward interval and paper validation remain required.
