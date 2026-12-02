# UTC-day anchored VWAP acceptance v1 — frozen hypothesis contract

## Status

**REJECTED_SCREEN (2026-12-03).** The owner pushed the five-asset fresh baseline. All five instruments were deeply negative at base and stress costs; the exact hypothesis is retired. The local test run was not included in the pushed artifact, so this review verifies the baseline CSV but does not independently verify pytest. Do not implement a second VWAP variant or tune this one.

## Hypothesis

On 15-minute linear USDT perpetual candles, a close crossing the current UTC-day anchored VWAP and then holding on the new side for a second completed bar may indicate intraday price acceptance. The strategy enters in the direction of acceptance and exits when price closes back through VWAP or when the UTC research day ends.

This is an acceptance/continuation test around a volume-weighted reference. It is not a mean-reversion-to-VWAP strategy, a generic price breakout, or a tick-level order-flow strategy.

## Frozen VWAP calculation

For each completed 15-minute candle:

- Anchor: UTC calendar day, reset at 00:00:00 UTC. This is a reproducible research boundary, **not an exchange-defined session open**.
- Use the candle's OKX `vol_quote` (quote turnover) and `vol_base` (base-currency traded quantity). Do not use `vol_contracts`.
- Daily VWAP:
  `VWAP(t) = cumulative_sum(vol_quote) / cumulative_sum(vol_base)`
  with both cumulative sums reset at the UTC day boundary and including the current completed candle.
- The VWAP is undefined until cumulative base volume for that UTC day is positive. Undefined VWAP means no signal.
- Both columns are mandatory and must be finite and non-negative. A zero base-volume bar must also have zero quote turnover, and a zero quote-turnover bar must have zero base volume. Thus each bar must have either both volume fields zero or both strictly positive. Invalid values or inconsistent zero-volume pairs are a hard data error; no proxy, fallback, rescaling or silent row drop is permitted.
- The local cache audit passed for all five 15-minute caches: zero duplicate timestamps, misaligned timestamps, gaps and zero-volume bars; UTC timestamps and base/quote volume fields were valid. Runtime validation is still required so future or alternate data cannot bypass the contract.

## Frozen signal and position rules

- Timeframe: 15m completed candles.
- Long acceptance:
  1. The previous completed candle's close is at or below its same-UTC-day VWAP.
  2. The current completed candle closes above its same-UTC-day VWAP.
  3. The immediately following completed candle also closes above its same-UTC-day VWAP.
  4. All three candles belong to the same UTC calendar day.
  5. The signal is confirmed at the close of the second consecutive candle above VWAP and is filled at the next candle open.
- Short acceptance is the exact mirror: previous close at or above VWAP, followed by two consecutive completed closes below their same-day VWAP; all three candles must belong to the same UTC day.
- A cross or hold spanning a UTC-day reset is not a signal. The first candle of a UTC day cannot itself complete a cross/hold sequence using the prior day's VWAP.
- Do not open a position from a signal on the 23:45 UTC candle, because its next-bar fill would occur after the anchor reset.
- One position at a time; no pyramiding or scaling. Long and short directions use identical rules.
- Long exit: a completed candle closes at or below its current same-day VWAP. Short exit: a completed candle closes at or above its current same-day VWAP. Exit at the next candle open under the engine's standard execution convention.
- UTC-day boundary: any open position is closed at the next open after the final candle of the UTC day (the 00:00 UTC open). No position is carried across the daily VWAP reset.
- Protective stop: close-based 2.0 × ATR(14), measured from the signal candle close, using the engine's existing stop and next-bar-open execution semantics. ATR uses Wilder smoothing and current completed data only.
- If the VWAP exit and protective stop are both eligible on the same candle, preserve the engine's existing stop/exit precedence; do not add an intrabar ordering assumption.

## Warm-up and data behaviour

- Require at least 14 valid bars for ATR(14); the daily VWAP itself starts afresh each UTC day and is undefined until positive cumulative base volume exists.
- No signal on missing/undefined VWAP or ATR.
- Require `timestamp_utc` (or the existing supported UTC timestamp field), OHLC, `vol_base`, and `vol_quote`. Use the engine's confirmed-candle filter and UTC index; do not convert to Philippine local time.
- No substitute use of `vol_contracts`, typical-price × volume, prior-day VWAP, rolling VWAP, or another volume field.

## Explicit exclusions

No EMA, ADX, CHOP, RSI, CMF or other indicator confirmation; no channel breakout; no volume spike filter; no deviation-band threshold; no second VWAP anchor; no alternate session/timezone; no target, trailing stop, funding-time avoidance, leverage change, scaling, ticker-specific rule, parameter sweep or asset exclusion.

## Universe and baseline protocol

Use identical rules on BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. Use the unchanged fresh-baseline interval (2026-03-02 inclusive to 2026-11-27 exclusive), 60 calendar days of unscored warm-up, $10,000 initial equity, 100% equity allocation, 1× leverage, no margin proxy, and no forced flat before funding. Use cached funding when available with the common runner's zero fallback, while clearly reporting funding coverage as incomplete. Base costs remain 5 bp fee + 2 bp slippage per side; stress costs remain 5 bp fee + 5 bp slippage per side.

## Screening and anti-overfit decision

- If all five instruments are non-positive at base costs, or the broad stress results are negative, classify **REJECTED_SCREEN**.
- Mixed cross-asset outcomes classify **MIXED_NOT_UNIVERSAL**.
- Only all-five positive base and stress results with controlled drawdown can qualify for **RETAIN_FOR_FURTHER_VALIDATION**. That is not deployment approval: complete funding data, a later untouched forward interval and paper validation remain mandatory.
- Preserve the full baseline CSV unchanged and report every instrument, including failures and drawdowns.
- Do not alter the VWAP anchor, hold length, entry/exit comparisons, ATR period or stop after inspecting results. Do not rescue weak results with filters, asset exclusions, alternate anchors, date selection or cosmetic variants.

## Known limitations

- UTC midnight is a convention for continuous 24/7 perpetual markets, not a natural session open. Results may depend on this predeclared boundary; it must not be shifted after seeing results.
- VWAP is computed from exchange-reported candle aggregate turnover and base quantity. It is not reconstructed from individual trades and contains no intrabar sequence information.
- The current historical interval is one screening period, not independent out-of-sample evidence. Funding coverage remains incomplete for four of five instruments in prior baselines, so returns may be optimistic.


## Frozen baseline screen — rejected (2026-12-03)

The owner pushed `results/fresh_baseline_20261202T220618Z.csv` (161 lines including header: 160 result rows, 32 configurations × five instruments). All 160 rows report `status=ok`. The common interval is 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up.

| Instrument | Base net return | Max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -93.70% | -93.95% | 1,874 | 0.522 | -97.96% |
| ETH | -93.19% | -93.25% | 1,955 | 0.614 | -97.90% |
| SOL | -96.62% | -96.95% | 1,909 | 0.511 | -98.93% |
| BNB | -92.69% | -92.98% | 1,775 | 0.473 | -97.48% |
| XRP | -95.18% | -95.59% | 1,905 | 0.502 | -98.47% |

Mean base net return: **-94.28%**; mean maximum drawdown: **-94.54%**; mean stress return: **-98.15%**. The strategy generated **9,418 trades** across the five instruments (1,884 average per asset). All five instruments failed at both cost levels, and all profit factors were below 1.

**Decision: `REJECTED_SCREEN`.** This is a universal failure under the frozen screen, not a marginal cross-asset disagreement. Retire this exact UTC-day VWAP cross-and-hold hypothesis. Do not change the UTC anchor, hold length, close comparisons, exit rule, ATR period or stop; do not add filters, reduce turnover through post-hoc gates, exclude assets or create cosmetic VWAP variants.

Funding coverage is incomplete: BTC 34.28%; ETH, SOL, BNB and XRP 0%. Results are not fully funding-adjusted and may be optimistic; however, the losses are so large that incomplete funding does not alter the screen decision. This remains one historical interval, not forward validation. Preserve the CSV unchanged. The pushed commit contains the baseline CSV, not a pytest log; this review does not claim independent test execution.
