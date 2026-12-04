# MTF structure integration audit — 2026-12-04

Command:

```bash
python tools/run_mtf_structure_audit.py
```

The audit completed successfully for four assets. It is an integration check only, not a portfolio backtest or a fully net return calculation. The one-unit trade ledger includes configured fee/slippage only; funding is not charged. It does not include position sizing, an equity curve, liquidation modeling, or funding cashflow.

| Asset | Bars | Long signals | Short signals | Closed trades | Wins before funding | Open | Pending | Funding coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BTC-USDT-SWAP | 77,760 | 45 | 42 | 85 | 19 | 0 | 0 | 277 / 810 (34.2%) |
| SOL-USDT-SWAP | 77,760 | 37 | 49 | 82 | 22 | 0 | 0 | 0 / 810 (0.0%) |
| BNB-USDT-SWAP | 77,760 | 39 | 55 | 85 | 17 | 0 | 0 | 0 / 810 (0.0%) |
| XRP-USDT-SWAP | 77,760 | 37 | 61 | 96 | 16 | 0 | 0 | 0 / 810 (0.0%) |

**Result:** PASSED — all four assets completed signal-to-execution integration with no open or pending trades at the audit boundary.

Funding coverage remains incomplete for the non-BTC assets and must be addressed before interpreting net performance.
