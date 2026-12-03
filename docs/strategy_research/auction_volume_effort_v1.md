# Strategy hypothesis: auction volume effort/result v1

## Research intent

Test the public post’s volume-based auction approach as a deterministic OHLCV strategy: effort is approximated by relative volume, result by candle spread relative to ATR, and auction value by a rolling volume-weighted profile. The strategy combines absorption, exhaustion, and Value Area acceptance/reclaim ideas.

This is **not direct order-flow reconstruction**. OHLCV candles do not expose aggressive market orders, passive limit orders, bid/ask delta, or a true volume-at-price profile. The implementation therefore uses an explicit proxy so the hypothesis can be tested without pretending that candle volume is order flow.

## Frozen proxy rules

Execution timeframe is 15m. The higher-timeframe gate is disabled in the supplied YAML so the strategy tests the volume/auction hypothesis itself.

For each bar:

- `effort = current vol_contracts / mean vol_contracts of the prior 96 bars`.
- `result = (high - low) / ATR(14)`.
- `typical price = (high + low + close) / 3`.
- `POC proxy = rolling 96-bar volume-weighted typical price`.
- `VAH proxy = 70th rolling percentile of typical price over 96 bars`.
- `VAL proxy = 30th rolling percentile of typical price over 96 bars`.

### Absorption confirmation

A long candidate requires the prior bar to be bearish, have effort at least 1.5, and have a narrow result no greater than 0.75 ATR. The current bar must be bullish, close above the prior close, have result at least 0.50 ATR, and have effort at least 1.25. A short candidate is the exact mirror.

### Exhaustion confirmation

A long candidate requires the prior bar to be bearish with effort no greater than 0.75 and result no greater than 0.75 ATR, followed by the same bullish confirmation bar described above. A short candidate is the mirror.

### Value Area acceptance and reclaim

- Long continuation: two consecutive closes above VAH proxy with effort at least 1.25.
- Short continuation: two consecutive closes below VAL proxy with effort at least 1.25.
- Long reclaim: prior close below VAL proxy and current close back at/above VAL proxy with effort at least 1.25.
- Short reclaim: prior close above VAH proxy and current close back at/below VAH proxy with effort at least 1.25.

The raw position exits when price crosses back through the POC proxy or when an opposite signal occurs. Fills use the repository convention: signal at bar close and next-bar-open execution. No pyramiding is used.

## Configuration

The supplied configuration is `strategies/auction_volume_effort_v1.yaml`. Parameters are frozen at:

- Volume/profile windows: 96 bars.
- ATR period: 14.
- Absorption effort: 1.5; confirmation effort: 1.25.
- Acceptance/reclaim effort: 1.25.
- Absorption and exhaustion spread ceiling: 0.75 ATR.
- Confirmation spread floor: 0.50 ATR.
- Exhaustion effort ceiling: 0.75.
- Value Area proxy: 30th–70th rolling typical-price percentiles.

## Research contract

Apply the same YAML rules across BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. Use the repository’s standard date, warm-up, fee, slippage and funding protocol. Do not tune thresholds after inspecting results, add ticker-specific overrides, or describe a positive backtest as proof of a live edge.

The attached source charts are preserved under `docs/strategy_research/assets/auction_volume_effort/` as visual provenance. Their labels describe bullish absorption, bullish exhaustion, pullbacks versus reversals, a VAH/POC/VAL entry model, and price-volume relationships. They are educational source material, not validated performance evidence.

## Limitations

The source post’s claims about effort, absorption, exhaustion, acceptance, and a “90%” low-volume-node probability are the author’s trading framework, not independently verified statistics. The repository implementation cannot see the order book and cannot distinguish market orders from limit orders. A backtest result would remain hypothetical and would require complete funding data, untouched forward validation, exchange-aware execution, and paper trading before any operational use.
