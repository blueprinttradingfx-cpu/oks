# Normalized Ease of Movement continuation v1 — frozen hypothesis contract

## Status

**REJECTED_SCREEN (2026-12-03).** The standard baseline completed all five assets successfully, but the strategy lost approximately 100% of equity on every asset and generated an extreme 37,267 trades. The exact hypothesis is retired; do not tune its formula, normalization, threshold, exit or add filters. The local pytest output was not included with the baseline commit, so test passage is not asserted.

## Hypothesis

A directional midpoint displacement achieved with unusually little quote turnover may indicate low-resistance movement. If normalized Ease of Movement (EOM) rises above its own trailing typical magnitude in a direction, that directional ease may persist briefly. Test continuation from that event until the EOM direction disappears.

This is not CMF accumulation/distribution pressure: it does not weight close location within the candle. It is not a generic return threshold: the movement is normalized by candle range and quote turnover. It is not a breakout of a rolling price high/low.

## Frozen data and formula

- Timeframe: completed 15-minute candles.
- Required columns: `high`, `low`, `close`, `vol_quote`; use the engine's confirmed-candle filter and UTC index.
- Use OKX quote turnover (`vol_quote`, USDT) rather than contract count or base quantity. No fallback to `vol_contracts` or `vol_base`.
- All required high, low, close and quote-volume values must be finite; `close` must be positive; `high >= low`; quote turnover must be strictly positive. Invalid or missing data is a hard data error, not a silent row drop.
- Let midpoint (M_t=(H_t+L_t)/2), prior close (C_{t-1}), and quote turnover (Q_t).
- Let the prior-turnover reference be (Q^{med}_t=median(Q_{t-96},...,Q_{t-1})), excluding the current candle. Require 96 prior valid observations and (Q^{med}_t>0).
- Define normalized movement (D_t=(M_t-M_{t-1})/C_{t-1}).
- Define normalized candle range (R_t=(H_t-L_t)/C_{t-1}).
- Define relative quote turnover (V_t=Q_t/Q^{med}_t).
- Define normalized EOM (E_t=(D_t \times R_t)/V_t). This is a scale-normalized EOM adaptation, not the raw textbook EMV number; the exact formula above is the tested indicator.
- Define the trigger magnitude (T_t=median(|E_{t-96}|,...,|E_{t-1}|)), excluding the current candle. Require 96 prior valid EOM observations and (T_t>0).
- A zero-range candle has (R_t=0), hence (E_t=0). No special substitution or smoothing is applied.
- Warm-up therefore requires enough prior candles to calculate both the 96-bar turnover reference and 96 prior EOM values; no signal until every required term is finite.

## Frozen entry, exit and risk rules

- Long entry: current (E_t>T_t) and prior (E_{t-1}<=T_{t-1}). Signal at completed candle close; fill at next candle open.
- Short entry: current (E_t<-T_t) and prior (E_{t-1}>=-T_{t-1}). Signal at completed candle close; fill at next candle open.
- One position at a time; no pyramiding or scaling. Long and short rules are symmetric.
- Long exit: completed candle EOM is <= 0; short exit: completed candle EOM is >= 0. Exit at next candle open.
- Protective stop: close-based 2.0 × ATR(14), measured from the signal candle close and executed with the engine's existing stop / next-bar-open semantics.
- If a stop and EOM exit are both eligible on the same candle, preserve the engine's existing precedence. Do not add an intrabar ordering assumption.
- No target, trailing stop, time exit, funding avoidance or forced session flatten.

## Explicit exclusions

No CMF, VWAP, ADX, CHOP, RSI, EMA, channel breakout, volume spike filter, candle-colour confirmation, higher-timeframe gate, price-return threshold, divergence, alternate volume proxy, second EOM formula, parameter sweep, ticker-specific rule, asset exclusion or post-result modification.

## Universe and baseline protocol

Apply identical rules to BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. Use the unchanged fresh-baseline interval (2026-03-02 inclusive to 2026-11-27 exclusive), 60 calendar days of unscored warm-up, $10,000 initial equity, 100% allocation, 1× leverage, no margin proxy and no forced flat before funding. Use cached funding where available with the common runner's zero fallback, while explicitly reporting incomplete funding coverage. Base costs remain 5 bp fee + 2 bp slippage per side; stress costs remain 5 bp fee + 5 bp slippage per side.

## Screening and anti-overfit decision

- All five non-positive at base costs, or broadly negative stress results: **REJECTED_SCREEN**.
- Mixed cross-asset outcomes or material stress failure: **MIXED_NOT_UNIVERSAL**.
- Only positive base and stress results on all five with controlled drawdown can qualify for **RETAIN_FOR_FURTHER_VALIDATION**; complete funding, a later untouched forward interval and paper validation remain mandatory.
- Preserve the full baseline artifact unchanged and report every asset, including failures, drawdowns, trade counts and profit factors.
- Do not change the EOM formula, 96-bar references, trigger rule, zero-cross exit or ATR stop after seeing results. No filters, parameter variants, asset exclusions or date selection to rescue the outcome.

## Known limitations

- The formula uses candle-level aggregated quote turnover, not individual trade prints or order-book depth.
- The 96-bar rolling median is a fixed normalization convention; it is not optimized or claimed to be optimal.
- A historical screen is not independent forward evidence. Funding coverage remains incomplete in the current repository datasets, so returns may be optimistic.


## Baseline result — REJECTED_SCREEN (2026-12-03)

Artifact: `results/fresh_baseline_20261203T013621Z.csv`.

| Instrument | Base return | Max DD | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -99.9975% | -99.9976% | 7,345 | 0.352 | -100.0000% |
| ETH | -99.9977% | -99.9978% | 7,545 | 0.448 | -100.0000% |
| SOL | -99.9966% | -99.9969% | 7,433 | 0.471 | -100.0000% |
| BNB | -99.9984% | -99.9984% | 7,475 | 0.273 | -100.0000% |
| XRP | -99.9976% | -99.9977% | 7,469 | 0.389 | -100.0000% |

Aggregate: mean base return **-99.9976%**, mean max drawdown **-99.9977%**, mean stress return **-100.0000%**, **37,267 trades** total (7,453 average per asset), mean profit factor **0.387**. All 165 baseline rows completed with `status=ok`; 33 strategy configs × five assets. Evaluation interval: 2026-03-02 inclusive to 2026-11-27 exclusive; 60 calendar days warm-up.

This is a clear rejection under the frozen screen. The very high turnover is a material observed characteristic, but it is not permission to optimize the trigger or add a turnover filter. The strategy is retired as written. The historical screen does not prove the entire EOM indicator family is ineffective; it rejects this exact formula and rule set. Funding coverage is incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), although funding cannot plausibly explain losses of this magnitude. The baseline artifact is preserved unchanged.