# LSR-02 — Prior-Range Sweep Reclaim Trend Continuation v1

**Status:** hypothesis frozen; awaiting owner-run tests and baseline.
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