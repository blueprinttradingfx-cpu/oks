# MTF bearish structure-break v1

## Status

**HYPOTHESIS_FROZEN — IMPLEMENTATION AND DATA-ALIGNMENT GATE PENDING**

This is a short-only, three-timeframe continuation hypothesis based on the owner's chart concept. It is not implemented, tested or backtested yet. The repository has 5m, 15m and 1H cache files, so the requested timeframes exist in the current data layout. Their completeness, alignment and coverage across all five instruments still require audit.

## Hypothesis

A bearish 1H regime and 15m directional momentum/structure confirmation create a setup. A subsequent 5m bearish market-structure break provides the entry. Hand-drawn trendlines are replaced by causally confirmed swing pivots to make the trigger deterministic and reproducible.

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
- A bearish structure break occurs when a completed candle closes strictly below the latest available confirmed swing low, and the immediately preceding completed candle closed at or above that same level.
- A pivot level can only be broken after its confirmation time. No retrospective pivot availability.

### 1H bearish regime

A 1H regime is bearish when the latest completed 1H close is strictly below its EMA(50). Otherwise no new short setup is permitted.

### 15m bearish setup

A 15m setup event occurs when all are true on the same completed 15m candle:

1. Latest completed 1H regime is bearish.
2. 15m MACD line is below zero.
3. 15m MACD histogram is below zero.
4. The 15m candle confirms a bearish structure break as defined above.

The setup event is valid for the next three completed 5m candles after that 15m candle closes (15 minutes). It is cancelled sooner if the latest completed 1H close is no longer below EMA(50), or if either 15m MACD condition is no longer true. At most one 5m entry may be taken from each 15m setup event.

### 5m short entry

After a valid 15m setup event exists, enter short when a completed 5m candle satisfies all of:

1. It confirms a fresh bearish 5m structure break.
2. 5m MACD histogram is below zero.
3. 5m RSI(14) is below 50.

The entry is at the next 5m candle open. A 5m structure break that occurred before the 15m setup became valid cannot be reused.

### Stop and target

- Initial stop distance reference: 2 × 5m ATR(14), measured on the 5m signal candle close.
- For a short, stop price = signal candle close + 2 × ATR(14).
- Enter at the next 5m open only if the entry price is below the stop price. Otherwise skip the trade.
- Initial risk R = stop price minus actual entry fill price.
- Take-profit = actual entry fill price minus 3 × R.
- No trailing stop, breakeven adjustment, partial exit, time exit, re-entry, pyramiding or scaling.
- One position maximum.

Stop and target are price-level orders evaluated against 5m candle OHLC after entry. If both stop and target are touched within the same 5m candle and intrabar order is unknowable, assume the stop was hit first (conservative sequencing). A gap through the stop fills at the candle open, with configured adverse slippage and fees. A gap through the target fills at the target price, subject to the same configured execution-cost model. The implementation must document exact fill accounting and test gap/touch cases.

### Position lifecycle

- Short-only. No long signals.
- A consumed 15m setup cannot generate another entry.
- No new entry while a position is open.
- After exit, wait for a new 15m setup event; do not reuse the old setup.

## Data and alignment requirements

- Need continuous 5m OHLCV caches for BTC, ETH, SOL, BNB and XRP covering the same scored interval as the standard baseline plus sufficient warm-up.
- Need corresponding 15m and 1H data for the same instruments.
- Validate duplicate/missing/misaligned timestamps, UTC alignment, candle confirmation status and OHLC integrity.
- 5m, 15m and 1H bars must be aligned to UTC epoch boundaries. A higher-timeframe bar is available only after its end time.
- Funding coverage and cost assumptions must be reported under the existing universal baseline protocol.

## Implementation gate

Do not add a strategy YAML to the standard baseline until all of the following exist:

1. Verified 5m, 15m and 1H data coverage for all five instruments, with timestamp and OHLC integrity audits.
2. A causal multi-timeframe alignment layer that exposes only completed 15m/1H bars to 5m decisions.
3. Intrabar stop/target execution with conservative same-candle ambiguity handling.
4. Deterministic unit tests for pivot confirmation, structure-break timing, timeframe alignment, setup expiry, one-entry-per-setup, ATR stop, 3R target, gaps and same-bar stop/target touches.
5. Full existing test suite passes locally without CI.

After the implementation gate, run the exact same 5-asset baseline interval and execution assumptions as the other candidates. No parameter sweeps, ticker-specific exceptions, asset exclusions or post-result rescue. Preserve artifacts unchanged. A positive historical screen is not approval; funding completeness, an untouched forward interval and paper validation remain required.
