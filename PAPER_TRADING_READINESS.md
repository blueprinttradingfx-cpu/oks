# Paper-trading readiness

**Status: NOT READY**

This repository is a research/backtesting lab. It must not be connected to a live trading account or used to submit live orders in its current state.

## Blocking gaps

- The `fixed_mmr_mark_candle_proxy` now uses mark-price OHLC for its trigger, but still applies a single fixed maintenance-margin rate and estimates liquidation fills from traded OHLC. Neither proxy reproduces OKX instrument-specific risk tiers, account-mode rules, liquidation latency, order-book fills or exact liquidation mechanics.
- There is no historical order-book / trade replay model for spread, queue position, maker non-fills, partial fills, adverse selection, or market impact.
- Funding coverage is incomplete for BTC and absent from the ETH/SOL/BNB/XRP holdout caches used in the recent studies.
- 2025 historical candles could not be retrieved; the available cross-instrument tests cover only part of 2026.
- There is no exchange account reconciliation, order-state machine, or verified kill-switch integration.

## Required gates before paper trading

1. **Exchange risk specification**
   - Load current instrument-specific contract multipliers, tick/lot sizes, maintenance-margin tiers, liquidation fees, mark-price source and account-mode rules.
   - Mark-price history ingestion and a fixed-MMR mark-trigger research proxy are implemented. Still add instrument-specific tier schedules, tier-boundary tests, account-mode rules, price-gap handling and reconciliation against documented exchange calculations.
   - Compare the simulator's liquidation events against documented exchange calculations.

2. **Execution replay**
   - Add timestamped bid/ask and trade/order-book data.
   - Model spread, latency, partial fills, maker queue priority, non-fills, taker impact and cancellations.
   - Reconcile simulated fills against recorded market events; do not infer maker fills from OHLC candles.

3. **Funding and data completeness**
   - Require complete funding coverage for the paper period, or make missing coverage an explicit blocking error.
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
