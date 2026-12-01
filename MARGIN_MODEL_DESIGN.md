# OKX isolated tiered-margin model design

## Current milestone: public risk-spec snapshots

Fetch a point-in-time instrument specification and isolated position-tier schedule:

```bash
python tools/okx_margin_spec.py --inst BTC-USDT-SWAP --td-mode isolated --out data/risk_specs
```

The tool calls:
- `GET /api/v5/public/instruments?instType=SWAP&instId=...`
- `GET /api/v5/public/position-tiers?tdMode=isolated&instType=SWAP&instFamily=...`

It stores contract face value, multiplier, contract-value currency, settlement currency, lot size, minimum size, tick size, and the tier schedule's `minSz`, `maxSz`, `mmr`, `imr` and `maxLever`.

The fetcher deliberately accepts only live linear USDT-settled SWAP instruments. It rejects inverse and non-USDT instruments rather than applying the wrong PnL or margin formula.

## Implemented research proxy

The engine now includes `okx_isolated_tiered_mark_proxy`, an **isolated linear-USDT tiered mark-trigger proxy**. The fixed-MMR models remain available for comparison. This model is still research-only and is not an exchange liquidation engine.

1. Convert target notional to contracts using `ctVal * ctMult * entry_price`, then round down to `lotSz`. Reject sizes below `minSz`.
2. Select the position tier from the actual contract count using the snapshot's `minSz` / `maxSz` ranges.
3. Enforce the selected tier's `maxLever` and use its `mmr` rather than a user-supplied constant.
4. Track isolated margin balance separately from account cash: initial position margin, entry fees, realised funding and any explicitly modelled margin adjustments.
5. Trigger against mark-price OHLC. For a linear USDT swap, unrealised PnL is face value × contracts × multiplier × (mark price − average entry price) for longs, with the sign reversed for shorts.
6. Use the selected tier MMR and configured liquidation-fee reserve in the maintenance threshold. For a linear USDT position, the proposed trigger is:

   ```
   position_notional(mark) = abs(contracts) * ctVal * ctMult * mark_price
   unrealized_pnl = side * abs(contracts) * ctVal * ctMult * (mark_price - entry_price)
   liquidate when isolated_margin_balance + unrealized_pnl
                <= position_notional(mark) * (tier_mmr + taker_fee_rate + liquidation_fee_rate)
   ```

   Here `side` is +1 for long and -1 for short. Isolated margin balance starts at initial margin and is reduced by entry fees and paid funding (or increased by received funding). The fee reserve includes both the simulator's exit taker fee and its separately charged liquidation fee. This is a conservative extension of OKX's published linear-contract isolated-margin relationship, not a verbatim exchange liquidation implementation; it remains an OHLC proxy.
7. Keep the liquidation fill estimate separate from the trigger: traded-candle OHLC plus slippage is still only a fill proxy, not an order-book execution.

The engine fails closed if the instrument, isolated margin mode, tier table, leverage limit, or mark-price coverage does not match the config. Regression tests cover contract rounding, tier selection, max leverage, isolated-margin versus free-cash treatment, mark-price PnL/funding and separate traded-price liquidation fills.

## Historical-data limitation

The public position-tiers endpoint returns the current schedule. It does not provide historical effective dates for previous tier changes. Each snapshot therefore records its retrieval time and is **not a historical tier schedule**. A future simulator may use a current snapshot as a clearly labelled current-rules stress proxy, but must not claim historically exact liquidation results from it.

Cross margin, portfolio margin, multi-currency collateral haircuts, open-order margin, user-specific fee tiers, manual margin additions, partial liquidation and ADL are outside this proposed isolated model.


## Official references

- [OKX API v5 — Public instruments and position tiers](https://www.okx.com/docs-v5/en/)
- [OKX — Futures PnL calculation rules, including isolated USDT-margined liquidation price and margin balance](https://www.okx.com/en-sg/help/futures-pnl-calculation-rules)

The simulator implementation must re-check these references and the current instrument metadata before treating any formula or tier field as authoritative.
