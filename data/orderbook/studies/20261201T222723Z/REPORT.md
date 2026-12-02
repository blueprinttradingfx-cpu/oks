# OKX prospective order-book depth study

- Started: 2026-12-01T22:27:23.014646+00:00
- Finished: 2026-12-01T23:28:13.136684+00:00
- Capture duration requested: 3600 seconds
- Instruments: BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP
- Target notionals: 100 USDT, 500 USDT, 1000 USDT
- Captured snapshots: 124032

## Summary

| Instrument | Target USDT | Snapshots | Mean spread (bps) | Buy median / p95 (bps) | Sell median / p95 (bps) | Buy full fills | Sell full fills |
|---|---:|---:|---:|---:|---:|---:|---:|
| BNB-USDT-SWAP | 100 | 22123 | 0.1783 | 0.0885 / 0.6919 | 0.0885 / 0.5313 | 96.8% | 97.9% |
| BNB-USDT-SWAP | 500 | 22123 | 0.1783 | 0.0885 / 0.8616 | 0.0885 / 0.7745 | 91.4% | 92.5% |
| BNB-USDT-SWAP | 1000 | 22123 | 0.1783 | 0.0886 / 0.9265 | 0.0885 / 0.8566 | 83.5% | 89.0% |
| BTC-USDT-SWAP | 100 | 34085 | 0.0169 | 0.0084 / 0.0084 | 0.0084 / 0.0084 | 99.9% | 100.0% |
| BTC-USDT-SWAP | 500 | 34085 | 0.0169 | 0.0084 / 0.0084 | 0.0084 / 0.0084 | 99.9% | 99.9% |
| BTC-USDT-SWAP | 1000 | 34085 | 0.0169 | 0.0084 / 0.0084 | 0.0084 / 0.0084 | 99.9% | 99.8% |
| ETH-USDT-SWAP | 100 | 35095 | 0.0607 | 0.0301 / 0.0302 | 0.0301 / 0.0302 | 99.9% | 99.9% |
| ETH-USDT-SWAP | 500 | 35095 | 0.0607 | 0.0301 / 0.0302 | 0.0301 / 0.0302 | 99.8% | 99.8% |
| ETH-USDT-SWAP | 1000 | 35095 | 0.0607 | 0.0301 / 0.0302 | 0.0301 / 0.0302 | 99.6% | 99.6% |
| SOL-USDT-SWAP | 100 | 32729 | 1.3790 | 0.6897 / 0.6925 | 0.6897 / 0.6925 | 100.0% | 100.0% |
| SOL-USDT-SWAP | 500 | 32729 | 1.3790 | 0.6897 / 0.6925 | 0.6897 / 0.6925 | 100.0% | 100.0% |
| SOL-USDT-SWAP | 1000 | 32729 | 1.3790 | 0.6897 / 0.6926 | 0.6897 / 0.6926 | 100.0% | 100.0% |

## Method and limitations

- Uses OKX public books5 top-five aggregated levels; this is not full-depth L2 or trade data.
- Each target is converted to contracts using the matching current linear USDT-settled swap metadata and rounded down to lot size.
- Slippage is the visible-book VWAP versus midpoint for an immediate marketable sweep; it excludes fees, funding, latency and market impact.
- Full-fill rate means the requested quantity fit entirely within the five visible levels in that snapshot.
- The current risk-spec snapshots are point-in-time metadata, not historical contract or tier rules.
- This prospective capture cannot reconstruct missing 2025 order books and is not evidence of historical execution quality.
- Results are descriptive; do not use them as a live execution guarantee or paper-trading readiness claim.

See study_manifest.json for file hashes and provenance.
