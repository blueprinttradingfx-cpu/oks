#!/usr/bin/env bash
# Cross-instrument validation on the ETH 2026 cache already included in this repository.
# Historical 2025 OKX candles could not be retrieved, so no 2025 OOT result is claimed.
# The first 60 days are indicator warm-up and are excluded from the scored period.
set -euo pipefail
cd "$(dirname "$0")"

python tools/out_of_time.py --data-dir data_eth --start 2026-03-02 --end 2026-11-27 \
  --inst ETH-USDT-SWAP --warmup-days 60 | tee results/oot_eth_2026_warmed.txt

# Cross-asset correlation and static equal-weight sleeves, with funding disabled for consistency.
python tools/portfolio_diversification.py
