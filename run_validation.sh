#!/usr/bin/env bash
# Validation for frozen strategies. Historical 2025 OKX candles could not be retrieved,
# so this script does NOT attempt to fetch or claim a 2025 out-of-time result.
# The ETH run is a cross-instrument check on 2026 data, scored only after a 60-day warm-up.
set -euo pipefail
cd "$(dirname "$0")"

# Fetch the full 2026 range so the first 60 days can warm indicators.
python okx_fetch.py --inst ETH-USDT-SWAP --bars 15m 1H --start 2026-01-01 --end 2026-11-27 --out data_eth_oot
# Start scoring after the warm-up; warm-up candles never enter the performance period.
python tools/out_of_time.py --data-dir data_eth_oot --start 2026-03-02 --end 2026-11-27 \
  --inst ETH-USDT-SWAP --warmup-days 60 | tee results/oot_eth_2026_warmed.txt
