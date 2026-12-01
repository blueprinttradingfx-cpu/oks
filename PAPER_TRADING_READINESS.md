# Paper-trading readiness

**Status: NOT READY**

This repository is a research/backtesting lab. It must not be connected to a live trading account or used to submit live orders in its current state.

## Blocking gaps

- The `fixed_mmr_mark_candle_proxy` uses a single fixed MMR. The `okx_isolated_tiered_mark_proxy` consumes current contract metadata and tier MMR, rounds to lot size and tracks isolated margin, but its tier snapshot is not historical and its liquidation fill is still estimated from traded OHLC. Neither model reproduces all exchange liquidation mechanics.
- There is no historical order-book / trade replay model for spread, queue position, maker non-fills, partial fills, adverse selection, or market impact.
- Funding coverage remains incomplete for the existing research caches. The engine now supports actual settlement timestamps and a cached_required mode, but the OKX history endpoint is limited to about three months and an eight-hour maximum-gap check cannot prove that every shorter-interval settlement was captured.
- 2025 historical candles could not be retrieved; the available cross-instrument tests cover only part of 2026.
- There is no exchange account reconciliation, order-state machine, or verified kill-switch integration.

## Required gates before paper trading

1. **Exchange risk specification**
   - Reconcile the isolated tiered proxy against additional documented OKX examples and instrument/account settings; obtain historical tier schedules if available, or keep historical backtests explicitly labelled as current-rules stress tests.
   - Mark-price history ingestion, current instrument-specific isolated tier snapshots, contract-size rounding, tier-boundary tests, max-leverage/IMR checks and a tiered mark-trigger research proxy are implemented. Still reconcile the formulas against more documented OKX examples, add explicit price-gap/mark-data stress cases, and obtain historical tier schedules if available.
   - Compare the simulator's liquidation events against documented exchange calculations.

2. **Execution replay**
   - Add timestamped bid/ask and trade/order-book data.
   - Model spread, latency, partial fills, maker queue priority, non-fills, taker impact and cancellations.
   - Reconcile simulated fills against recorded market events; do not infer maker fills from OHLC candles.

3. **Funding and data completeness**
   - Use cached_required for funding-sensitive runs, fetch a cache spanning the full paper period, and reconcile settlement counts against an independent authoritative source; the current eight-hour gap check alone is not enough to prove shorter-interval completeness.
   - Preserve raw-data hashes and exchange timestamps for every run.

4. **Demo-account adapter only**
   - Use an exchange demo/paper environment, never mainnet credentials.
   - Keep secrets outside the repository and restrict permissions; no withdrawal permission.
   - Implement idempotent client order IDs, reconnect recovery, order/position reconciliation and a manual kill switch.

5. **Shadow-run acceptance**
   - Run without capital at risk for a sustained period.
   - Reconcile every signal, order, partial fill, fee, funding payment and position change.
   - Compare actual demo fills with simulated assumptions and document unexplained differences.
   - Set and test maximum notional, leverage, daily loss, drawdown and stale-data limits before any further step.

## Current policy

No live execution is implemented or enabled. Both fixed-MMR proxies and cost-sensitivity scenarios are research tools only. Do not treat positive backtest or cross-instrument results as authorization to paper trade; the blocking gaps above must be addressed first.
