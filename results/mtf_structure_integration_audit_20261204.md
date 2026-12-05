# MTF structure integration audit — 2026-12-04

Command:

```bash
python tools/run_mtf_structure_audit.py
```

The audit completed successfully for four assets. It is an integration check and screening diagnostic only, not a portfolio backtest or a fully net return calculation. Base/stress figures compound sequential trade returns at 100% notional, 1x, one position at a time. Base costs are 5 bp fee + 2 bp slippage per side; stress costs are 5 bp fee + 5 bp slippage per side. Funding is not charged. It does not include position sizing, an intratrade marked-to-market equity curve, liquidation modeling, or funding cashflow.

| Asset | Bars | Long/short signals | Closed | Wins | Profit factor | Avg R | Base | Stress | Funding coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BTC-USDT-SWAP | 77,760 | 45 / 42 | 85 | 19 | 0.52 | −0.55 | −13.2% | −15.8% | 277 / 810 (34.2%) |
| SOL-USDT-SWAP | 77,760 | 37 / 49 | 82 | 22 | 1.08 | −0.19 | +2.4% | −6.5% | 0 / 810 (0.0%) |
| BNB-USDT-SWAP | 77,760 | 39 / 55 | 85 | 17 | 0.45 | −0.60 | −18.5% | −22.5% | 0 / 810 (0.0%) |
| XRP-USDT-SWAP | 77,760 | 37 / 61 | 96 | 16 | 0.57 | −0.58 | −22.0% | −26.8% | 0 / 810 (0.0%) |

**Result:** PASSED — all four assets completed signal-to-execution integration with no open or pending trades at the audit boundary.

Funding coverage remains incomplete for the non-BTC assets and must be addressed before interpreting net performance.
