# CMF pressure persistence v1 — frozen hypothesis contract

## Status
**MIXED_NOT_UNIVERSAL — screened and retired (2026-12-03).** The frozen rules below were evaluated in the five-asset baseline. The hypothesis is not approved; its exact form must not be tuned or recreated cosmetically.

## Hypothesis
On 15-minute OKX perpetual candles, sustained close-location-weighted volume pressure (accumulation or distribution) may precede directional price movement. CMF is used as the primary signal, not as a decorative filter on another strategy. This is not an overbought/oversold mean-reversion system and does not require a price-channel breakout.

## Exact indicator
Chaikin Money Flow (CMF), rolling period 96 bars:
- Money Flow Multiplier = ((close - low) - (high - close)) / (high - low).
- If high equals low, multiplier is defined as zero for that bar.
- Money Flow Volume = multiplier × `vol_contracts`.
- CMF(96) = rolling sum of Money Flow Volume / rolling sum of `vol_contracts`.
- Current bar is included. A zero rolling volume denominator or insufficient warm-up produces undefined CMF and no signal.
- Required volume must be finite and non-negative. Missing or invalid volume data is an explicit data error; it is never silently replaced.

## Frozen rules
- Timeframe: 15m.
- CMF period: 96 bars (24 hours).
- Pressure threshold: +0.10 for accumulation / -0.10 for distribution.
- Persistence: three consecutive completed CMF values at or above +0.10 for a long entry; three consecutive values at or below -0.10 for a short entry.
- Signal is decided at the close of the third qualifying bar and filled at the next bar open.
- Long exits when CMF falls to or below +0.05. Short exits when CMF rises to or above -0.05.
- Shared protective stop: close-based 2.0 × ATR(14), measured from the signal close, with the engine's existing next-bar-open execution convention.
- One position at a time; no pyramiding.
- Higher-timeframe alignment is disabled.

## Explicit exclusions
No EMA/ADX/CHOP/RSI confirmation, price breakout, divergence rule, volume spike requirement, target, trailing/time exit, funding-time avoidance, scaling, ticker-specific rule, parameter sweep, or asset exclusion.

## Data, warm-up and execution
All five instruments BTC, ETH, SOL, BNB and XRP use identical parameters and rules. CMF needs 96 bars of valid 15m OHLCV; ATR(14) and the 60-calendar-day baseline warm-up remain governed by the common runner. The common execution protocol remains $10,000 initial equity, 100% equity fraction, 1× leverage, 5bp fee + 2bp slippage per side at base, and 5bp fee + 5bp slippage per side under stress. Cached funding is used when available with the existing zero fallback; funding coverage must be reported.

## Screening and anti-overfit decision
Use the unchanged fresh baseline interval (2026-03-02 inclusive to 2026-11-27 exclusive), 60 unscored calendar days of warm-up, and the standard five-asset universe. Reject if all five are non-positive at base costs or the broad stress results fail; classify mixed cross-asset outcomes as `MIXED_NOT_UNIVERSAL`. Only all-five positive base and stress results with controlled drawdown can qualify for further validation; even then funding completeness, untouched forward data and paper validation remain mandatory.

Do not alter CMF period, thresholds, persistence length, release levels, ATR stop, or exit rules after inspecting results. Do not rescue a weak outcome with filters, exclusions or cosmetic variants. Preserve the baseline artifact unchanged.


## Baseline result (2026-12-03)

Artifact: `results/fresh_baseline_20261202T214121Z.csv` — 155 rows (31 strategy configurations × five instruments), all runs successful. Evaluation: 2026-03-02 inclusive to 2026-11-27 exclusive; 60 unscored calendar days of warm-up.

| Instrument | Base return | Stress return | Max drawdown | Trades | Profit factor |
|---|---:|---:|---:|---:|---:|
| BTC | +7.98% | +0.72% | -13.25% | 116 | 1.126 |
| ETH | -16.00% | -20.34% | -24.80% | 88 | 0.755 |
| SOL | -1.88% | -7.16% | -21.10% | 92 | 0.972 |
| BNB | -1.87% | -9.23% | -27.42% | 130 | 0.970 |
| XRP | +0.58% | -5.45% | -23.19% | 103 | 1.009 |

Mean base return: -2.24%. Mean stress return: -8.29%. Mean max drawdown: -21.95%. Only two assets were positive at base costs and only BTC remained positive under stress. **Decision: `MIXED_NOT_UNIVERSAL`.** Do not tune CMF period, pressure/release thresholds, persistence, stop or exit rules; do not add filters or exclude assets.

Funding coverage is incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%). Results may be optimistic and are not independent forward validation. Preserve the CSV unchanged. The review inspected committed results only; it did not execute tests or trigger CI.
