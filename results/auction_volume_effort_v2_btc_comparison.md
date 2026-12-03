# Auction Volume Effort v2 — BTC ablation comparison

This is a diagnostic BTC screen using the same 15-minute data, next-bar-open execution, funding mode, and base costs as the v1 benchmark. It is not a live-trading claim and does not replace the required cross-asset and stress-cost validation.

## Results

| Variant | Net return | Max drawdown | Trades | Win rate | Profit factor | Turnover | Fees | In-sample | Out-of-sample | OOS Sharpe |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 baseline | -60.76% | -68.23% | 1085 | 21.57% | 0.763 | 1377.2x | 6,886 | -54.97% | -12.87% | -1.09 |
| v2 throttle | -58.10% | -60.84% | 850 | 20.94% | 0.710 | 1059.5x | 5,298 | -51.79% | -13.09% | -1.37 |
| v2 multi-bar acceptance | -25.83% | -50.49% | 723 | 25.45% | 0.896 | 1159.7x | 5,799 | -38.41% | 20.43% | 1.99 |
| v2 anti-churn | -22.61% | -44.79% | 676 | 26.78% | 0.911 | 1163.4x | 5,817 | -26.31% | 5.01% | 0.67 |
| v2 combined | -13.85% | -28.69% | 463 | 28.08% | 0.928 | 826.9x | 4,134 | -19.62% | 7.18% | 0.96 |

## Interpretation

- The combined variant is the best BTC screen: it reduces the v1 loss from **-60.76% to -13.85%**, cuts maximum drawdown from **-68.23% to -28.69%**, and reduces trades from **1,085 to 463**.
- Multi-bar acceptance and anti-churn each improve the result materially on this sample. The throttle-only variant reduces activity but is worse than the other two ablations, suggesting that simply standing aside in elevated volatility is not enough.
- The combined variant remains negative in-sample with profit factor below 1.0. Its positive out-of-sample segment must be treated as a hypothesis for untouched cross-asset and stress-cost testing, not as validation.
- The v2 implementation keeps fixed position sizing; no regime-dependent sizing was included, so the table isolates signal and state-machine changes.
