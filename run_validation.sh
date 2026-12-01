#!/usr/bin/env bash
# Out-of-time and second-instrument validation of the frozen strategies (incl. the v3 profit lock).
# Needs network access to www.okx.com. Takes a few minutes. No parameter is changed anywhere.
set -euo pipefail
cd "$(dirname "$0")"
# 1) BTC, the year BEFORE the lab data (never seen by any tuning)
python okx_fetch.py --inst BTC-USDT-SWAP --bars 15m 1H --start 2025-01-01 --end 2026-01-01 --out data_oot
python tools/out_of_time.py --data-dir data_oot --start 2025-01-01 --end 2026-01-01 | tee results/oot_btc_2025.txt
# 2) ETH, the same year as the lab data (different instrument, never tuned on)
python okx_fetch.py --inst ETH-USDT-SWAP --bars 15m 1H --start 2026-01-01 --end 2026-11-27 --out data_eth
python tools/out_of_time.py --data-dir data_eth --start 2026-01-01 --end 2026-11-27 --inst ETH-USDT-SWAP | tee results/oot_eth_2026.txt
# 3) ETH, the earlier year as well (both unseen at once)
python okx_fetch.py --inst ETH-USDT-SWAP --bars 15m 1H --start 2025-01-01 --end 2026-01-01 --out data_eth_oot
python tools/out_of_time.py --data-dir data_eth_oot --start 2025-01-01 --end 2026-01-01 --inst ETH-USDT-SWAP | tee results/oot_eth_2025.txt
