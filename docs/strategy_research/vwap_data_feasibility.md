# VWAP data and session feasibility audit

## Decision

**FEASIBLE WITH EXPLICIT LIMITATIONS.** The repository's OKX candle parser already preserves the two fields needed to calculate trade-weighted VWAP for the five linear USDT perpetual instruments: base-currency volume (vol_base) and quote-currency turnover (vol_quote). A consistent, reproducible daily anchor can be defined as the UTC calendar day.

Do not describe this as an exchange-defined trading session. These perpetual markets trade continuously; 00:00 UTC is a research convention, not a natural market open. The candidate should therefore be named **UTC-day anchored VWAP acceptance/rejection**, not generic session VWAP.

No VWAP strategy or signal implementation is approved by this audit. A separate falsifiable hypothesis contract is still required before coding.

## Repository findings

### Timestamp and bar semantics

- okx_fetch.py parses OKX candle timestamps from Unix milliseconds and writes timestamp_utc as an ISO-8601 UTC timestamp ending in Z.
- The data loader in strategy_engine.py::_read_candles parses either timestamp_utc or legacy timestamp with pd.to_datetime(..., utc=True).
- Candle timestamps are used as bar-opening timestamps; the engine excludes unconfirmed candles (confirm != 1) and sorts the index.
- The fixed baseline and out-of-time runner interpret their evaluation boundaries as UTC.
- The five instruments are BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP and XRP-USDT-SWAP. They share a 15-minute bar interval and USDT quote currency in the current research universe.

### Volume fields and units

okx_fetch.py::parse_candles maps the OKX response fields as follows:

| Repository column | OKX response field | Unit for SWAP instruments | VWAP use |
|---|---|---|---|
| vol_contracts | vol | Number of contracts | Do not use as the VWAP weight; contract values can differ by instrument |
| vol_base | volCcy | Base currency quantity | Denominator: traded base quantity |
| vol_quote | volCcyQuote | Quote currency quantity (USDT for these instruments) | Numerator: traded quote turnover |

The OKX API documentation defines vol for derivatives as contract count, volCcy as base-currency volume, and volCcyQuote as quote-currency volume. This distinction matters: weighting by vol_contracts would make the calculation depend on contract specifications. For the five USDT swaps, vol_quote / vol_base is dimensionally a USDT-per-base-unit price for every instrument.

The current data loader does not validate the presence, finiteness, non-negativity, or pairwise consistency of vol_base and vol_quote. The existing CMF family validates vol_contracts only. Therefore, actual local cache validation is still a required pre-implementation check; the fetcher schema alone does not prove every historical cache file is complete and clean.

## Frozen calculation convention for a future hypothesis

If VWAP research proceeds, use this single convention across all five instruments:

- Timeframe: 15-minute completed candles.
- Anchor: each UTC calendar day, beginning with the candle whose opening timestamp is 00:00:00 UTC.
- Formula at completed bar t:

  VWAP(t) = cumulative_sum(vol_quote) / cumulative_sum(vol_base)

  where both cumulative sums restart at 00:00 UTC each day and include the current completed bar.
- This uses the exchange-provided quote turnover and base volume, rather than approximating trade price with typical price times volume. It therefore aggregates the candle-level trade turnover/quantity fields directly.
- Require both columns to exist and contain only finite, non-negative values. A bar with zero base volume must also have zero quote volume. Invalid values or inconsistent zero-volume pairs must fail closed with a data error; do not substitute vol_contracts or another proxy.
- Bars with both volume fields equal to zero contribute nothing. VWAP remains undefined until cumulative base volume is positive; undefined VWAP means no signal.
- Treat all instruments identically. No per-ticker contract multipliers, volume rescaling, session offsets, or fallbacks.
- Keep the existing UTC candle index. Do not convert to local Philippine time or exchange display time inside the indicator.

## Limitations and unresolved checks

1. **The anchor is conventional, not a true session open.** Perpetual swaps trade 24/7. UTC midnight is selected because it is deterministic, matches the repository's timestamp and baseline conventions, and is common across the five instruments. It must not be selected or shifted based on backtest outcomes.
2. **VWAP is only as reliable as the stored aggregate volume fields.** The fetcher maps OKX fields correctly, but the loader currently does not validate vol_base/vol_quote. Inspect representative 15m cache rows for all five instruments before implementation and add fail-closed validation/tests.
3. **Do not use contract volume.** Contract counts are not comparable weights when contract sizes differ. CMF's existing use of vol_contracts is ratio-normalized and is a separate calculation; it does not justify using contract count for VWAP.
4. **The calculation is exact only to the aggregate fields supplied by OKX.** It is a session aggregate of exchange-reported quote turnover divided by base quantity, not a tick-by-tick reconstruction from trades. It does not recover intrabar sequence or the order-book state.
5. **No strategy hypothesis is frozen here.** A VWAP reclaim, acceptance, rejection, and mean-reversion-to-VWAP are different behaviours. The next document must select one falsifiable behaviour and define entries, exits, stop, warm-up, and rejection criteria without testing several variants.

## Pre-implementation checklist

- [ ] Run `python tools/audit_vwap_data.py` locally to confirm every cached 15m file for all five instruments contains vol_base and vol_quote.
- [ ] Review the audit output for finite/non-negative values, zero-volume pair consistency, and candle quote/base ratios within each candle's low/high.
- [ ] Confirm all timestamps are UTC 15-minute boundaries and that the day anchor resets at 00:00 UTC.
- [ ] Add deterministic tests for cumulative quote/base calculation, UTC reset, zero-volume bars, missing columns, non-finite/negative values, and inconsistent zero-volume pairs.
- [ ] Write and review a separate frozen UTC-day anchored VWAP hypothesis contract before implementing any signal.
- [ ] Run the unchanged five-asset baseline only after the contract, code, and tests are complete.

## Reference

OKX API v5 documentation, Market Data GET /api/v5/market/history-candles, response fields vol, volCcy, volCcyQuote, ts, and confirm: https://www.okx.com/docs-v5/en/#rest-api-market-data-get-candlesticks-history

Repository files inspected: okx_fetch.py, strategy_engine.py, tools/fresh_baseline.py, tools/out_of_time.py, and signals.py. A local cache checker is provided at tools/audit_vwap_data.py; it has not yet been run against the repository owner's local data directories.
