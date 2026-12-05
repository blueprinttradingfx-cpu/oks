# LSR-02 — Prior-Range Sweep Reclaim Trend Continuation v1

**Status:** screened and retired — `MIXED_NOT_UNIVERSAL` (2026-12-05).
**Purpose:** replace only LSR-01's 15m strict confirmed-pivot sweep/reclaim bottleneck. LSR-01 and all its artifacts remain unchanged.

## Frozen rules

### 4H regime and 1H retest
Use LSR-01 unchanged: 4H close/EMA50/EMA200/slope regime; 1H strict confirmed 2L/2R pivot retest; 1H event valid for the next four completed 15m decisions and invalidated if the 4H regime ends.

### 15m prior-range sweep/reclaim — changed
During an active 1H retest window, calculate the prior 8 completed 15m candles' range, excluding the current candle.
- Long reference: minimum low of the previous 8 completed 15m candles.
- Short reference: maximum high of the previous 8 completed 15m candles.
- Long: current low strictly below the prior-range low, current close strictly above that level, and close location `(close - low) / (high - low) >= 0.60`.
- Short: current high strictly above the prior-range high, current close strictly below that level, and close location `(high - close) / (high - low) >= 0.60`.
- Zero-range candles cannot qualify. Candle color is not separately required.
- The 4H regime must still match. A qualifying 15m event consumes its parent 1H retest.

This replaces the delayed 2L/2R 15m swing pivot with a causal rolling local range and replaces the same-color requirement with a directional close-location threshold. Both 8 bars and 0.60 are frozen; no parameter sweep.

### 5m trigger
Use LSR-01 unchanged: during the next three completed 5m decisions, close strictly beyond the 15m reclaim candle high/low, relative volume >= 1.20 versus the previous 20 completed 5m candles (excluding current), and matching live 4H regime. Fill next 5m open; one trigger per reclaim.

### Risk and execution
Use LSR-01 unchanged: one position per instrument; 1x full-equity notional; stop at the 15m sweep extreme +/- 0.25 x 5m ATR(14) on trigger close; discard if next-open fill is on the wrong side of stop; fixed 3R target; intrabar stop-first ambiguity; adverse stop-gap slippage; target limit fill at target; entry/exit fees; cached funding cashflows; require a fresh 1H retest and later 15m reclaim after exit.

## Baseline protocol
Five instruments BTC, ETH, SOL, BNB, XRP; 2026-03-02 inclusive to 2026-11-27 exclusive; 60 calendar days warm-up; $10,000 equity; 100% allocation; 1x; 5bp fee per side; base 2bp slippage per side; stress 5bp slippage per side. Use cached funding when available, report coverage, and do not impute missing data as actual zero.

## Anti-overfitting and decision
Apply identical rules to all five instruments. Do not change the lookback, close-location threshold, 1H/4H logic, 5m trigger, stop, target, costs, or evaluation window after inspecting results. Preserve LSR-01 unchanged. More signals are not automatically better: judge profitability, drawdown, stress performance, trade count and funding completeness. This is one historical screen, not forward validation or live-trading approval.

## Implementation
Signal engine: `lsr02.py`. Dedicated baseline runner: `tools/run_lsr02_baseline.py`. Tests: `tests/test_lsr02.py`. The runner mirrors the LSR-01 baseline protocol. Owner-run tests and baseline are pending; no CI is to be triggered.

## Baseline outcome — mixed and not universal (2026-12-05)

Owner-run validation: 3 focused tests passed; full test suite passed (467 tests). The five-asset baseline completed successfully (5/5). Artifact: `results/lsr02_baseline_20261205T043057Z.csv`.

| Instrument | Base net return | Max drawdown | Stress net return | Trades | Signals | Funding coverage |
|---|---:|---:|---:|---:|---:|---:|
| BTC | -2.61% | -2.82% | -2.84% | 4 | 4 | 34.3% |
| ETH | -1.42% | -1.42% | -1.53% | 2 | 2 | 0.0% |
| SOL | +4.37% | -2.71% | +4.39% | 2 | 2 | 0.0% |
| BNB | -0.67% | -2.71% | -0.82% | 5 | 5 | 0.0% |
| XRP | -4.18% | -6.70% | -4.35% | 3 | 3 | 0.0% |

Mean base return was **-0.90%**, mean stress return **-1.03%**, and mean max drawdown **-3.27%**. The baseline generated 16 trades from 16 signals. Only SOL was profitable at base and stress costs, but that result consists of just two trades.

**Decision: `MIXED_NOT_UNIVERSAL — RETIRED`.** Do not tune the 8-bar prior range, 0.60 close-location threshold, 1H/4H context, 5m trigger, stop, target or filters; do not create a SOL-only variant or exclude losing instruments. The low trade count is not evidence of improved quality. LSR-02 produced 16 trades, close to LSR-01's 14 and far below LSR-03's 197. Preserve the artifact unchanged.

Funding remains incomplete (BTC 34.28%; all other assets 0%), so these results are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation.