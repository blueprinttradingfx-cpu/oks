# BTC-USDT Strategy Lab (v2.11)

Config-driven research package for BTC-USDT perpetual-swap backtests on locally cached OKX data. One shared
execution plan feeds two engines (a built-in marked-to-market simulator and VectorBT), so they cannot drift apart.
See `AUDIT.md` for what changed from v1 and why.

## Layout
- `strategy_engine.py` – config schema (strict), data layer, signals, execution plan, simulator, metrics.
- `runners/quant_lab_runner.py` – reference engine (models funding).
- `runners/vectorbt_runner.py` – cross-check: replays the same plan through VectorBT (no funding).
- `run_all.py` – runs every `strategies/*.yaml` through both engines, then gates on parity.
- `tests/` – pytest suite (`pytest` from this directory). Warnings are errors.
- `walkforward.py` – rolling train/test evaluation: picks `entry_band`/`min_hold_bars` on each train window only, scores the next unseen window (tested).
- `okx_fetch.py` – downloads OKX swap candles into the `data/` layout (`python okx_fetch.py --start 2025-01-01 --end 2026-01-01 --out data_oot`). Needs network access to www.okx.com; HTTP layer untested, everything else tested. No funding (OKX serves only ~3 months).
- `tools/out_of_time.py` – runs all frozen strategies on another period/data folder with no parameter changes.
- `signals.py` – indicators, entry/exit state machines, the exit layer and the signal-family registry.
- `strategies/families/` – breakout, mean-reversion and momentum strategies in the four starter roles (fast/slow/conservative/altbias); parameters fixed up front, untuned.
- `strategies/starters/` – the four v1 starters migrated as authored (flat window at the 00:00 settlement); `strategies/starters_noflat/` – same signals without it.
- `tools/starters_report.py` – side-by-side metrics + cost sensitivity for strategy folders (writes `results/starters_report.csv`).
- `tools/drawdown_report.py` – drawdown depth/dates/recovery/time underwater (incl. intrabar-adjusted) for the three passers.
- `tools/consistency_screen.py` – 7-test pass/fail screen across strategy folders.
- `tools/exits_study.py` – ATR stop/trail study on the winners; `tools/monthly_stability.py` – month-by-month returns for strategy folders. Untested scripts.
- `strategies/giveback/` – the three passers plus the profit-lock exit (`exits.giveback_atr` / `giveback_frac`); `tools/giveback_grid.py` – 7x4 sensitivity grid of that exit (`results/giveback_grid.csv`); `python tools/drawdown_report.py --giveback`; `python tools/monthly_stability.py --out monthly_stability_giveback.csv strategies/giveback`.
- `run_validation.sh` – BTC 2025 out-of-time + ETH 2026/2025 second-instrument runs of every frozen strategy (needs www.okx.com); `tools/giveback_walkforward.py` – walk-forward test of the lock settings; `tools/reentry_study.py` – rejected re-entry idea, kept for the record.
- `tools/trend_matrix.py` – plan matrix for the EMA family: 15m/5m x with/without 1h bias (5m spans scaled x3). Writes `results/trend_matrix.csv`.
- `tools/turnover_sweep.py` – exploratory sweep of `entry_band` × `min_hold_bars` (in-sample selection; untested script).
- `data/` – cached OKX 5m / 15m / 1H candles and partial funding history (Aug 26 → Nov 27 only).
- `results/<strategy_id>/<engine>/` – `metrics.json`, `trades.csv`, `equity_curve.csv` (marked to market).
- `results/_archive_pre_refactor/` – v1 outputs, kept only for comparison.

## Run
```bash
pip install -r requirements.txt
pytest                      # full automated test suite (needs vectorbt installed for engine-parity tests)
python run_all.py           # both engines + parity gate (exit 1 on any failure/mismatch)
python run_all.py --strategy-dir strategies/starters_noflat   # a different strategy folder
python run_all.py --engines quant_lab   # without VectorBT (no parity gate, none claimed)
python walkforward.py       # walk-forward: 120d train / 30d test / 30d step
python runners/quant_lab_runner.py --strategy strategies/ema_trend_15m_1h.yaml
```

## Runner contract (tested in `tests/test_runners.py`)
- Both engines write identical schemas (metrics keys, trade columns, equity timestamps) and use the same
  `exit_reason` vocabulary: `signal`, `flat_window`, `end_of_data`, `liquidated`.
- Equity curves track each other bar by bar; engines agree on 5m, 15m and 1H.
- Results are byte-for-byte deterministic. `metrics.json` carries `run_info`: python/pandas/numpy (and vectorbt)
  versions and the sha256 of every data file used, plus `config_sha256`.
- `run_all.py` isolates failures: a broken YAML is reported and the rest still run (exit 1 at the end).

## Execution conventions
Signal from bar *i*'s close fills at bar *i+1*'s open. Fills pay `slippage_per_side` against you plus
`fee_per_side` on fill notional. Size is fixed at entry (`equity × equity_fraction × leverage`). Equity is marked
to market every bar. An open position is closed at the last close. Funding settles at 00/08/16 UTC: a position pays
if it was held over the bar that ends at the settlement; long pays when the rate is positive. The full list is at
the top of `strategy_engine.py`.

## Signal families (`signals.type`)
| type | parameters |
|---|---|
| `ema_trend` | `fast_ema`, `slow_ema`, `entry_band`, `min_hold_bars` |
| `donchian_breakout` | `lookback`, `exit_lookback`, `volume_window`, `volume_mult` (0 = off) |
| `mean_reversion` | `bb_window`, `bb_k`, `rsi_period`, `rsi_low`, `rsi_high` |
| `momentum` | `lookback`, `threshold`, `volume_window`, `volume_mult` |
| `auction_volume_effort` | `volume_window`, `profile_window`, `atr_period`, effort/result and Value Area proxy parameters |
| `mtf_ema_rsi_macd` | `variant` (MTF-A..H), optional `overlay` (ADX/ATR/VOL/CCI); supports 1H/15m and 15m/5m |

`signals.higher_timeframe.mode`: `trend_follow` (longs need a bullish 1h bias, shorts a bearish one) or `range_only`
(trade only while the 1h EMA gap is within `max_gap`); `require_alignment: false` switches the 1h gate off.
Optional `exits:` `atr_period`, `stop_atr`, `trail_atr`, `max_hold_bars`, and the profit lock `giveback_atr` + `giveback_frac` (set together: once the best close is >= `giveback_atr` ATRs in favour, exit when the open gain falls to `1 - giveback_frac` of that best gain). All are bar-close checks with next-open fills.
Volume uses the `vol_contracts` column.

## Config notes
- Unknown, legacy or unsupported keys raise `ConfigError` (nothing is silently ignored).
- `execution.flat_before_funding` is **off** by default; enabling it adds up to 3 round trips per day.
- `costs.funding.mode`: `none` | `cached_when_available` | `cached_with_fallback` (uses `fallback_rate_per_8h`
  where the cache has no data). `metrics.json` reports `funding_coverage`.
- `validation.out_of_sample_fraction` produces `in_sample` / `out_of_sample` blocks. Parameters are not tuned
  on the first block, so treat it as a stability check, not proof of an edge.
- `signals.entry_band` (EMA-gap entry threshold, hysteresis on exit) and `signals.min_hold_bars` cut turnover; both default to 0 (plain crossover).
- Leverage above 1 requires an explicit margin model. `fixed_mmr_candle_proxy` uses traded OHLC and a fixed MMR;
  `fixed_mmr_mark_candle_proxy` uses mark OHLC for the trigger; `okx_isolated_tiered_mark_proxy` uses a current
  isolated OKX tier snapshot, lot-size rounding, tier MMR/IMR and isolated-margin accounting. The latter two require
  mark-price candles. All are research proxies, not exchange liquidation engines; the tier snapshot is not historical.
  VectorBT cannot model any margin/liquidation proxy; use quant_lab for those runs.
- `costs.slippage_per_side` is a fixed adverse fill-price assumption, not a measured spread. Cost-sensitivity
  scenarios are available through `tools/execution_cost_sensitivity.py`.

## Adding a strategy
Copy the YAML, change `strategy_id` and parameters, run `python run_all.py`. A new signal type needs code in
`build_signals` plus a schema entry; the YAML stays declarative.

## Caveats
Hypothetical backtests. Funding cache coverage is incomplete. Next-open fills are taker orders with fixed fees and
slippage. OHLC candles cannot reproduce spread changes, order-book depth, market impact, maker queue position,
partial fills or non-fills. The tiered model uses a current (not historical) tier schedule and traded-OHLC liquidation
fill estimates; it does not reproduce account-specific exchange liquidation. Do not treat these results as
paper/live-ready; exchange-aware fills, reconciliation against documented exchange examples and a paper-trading
period are still required.

## Additional 2026 validation datasets

The repository also includes 2026 OKX 5m, 15m, and 1H data for `SOL-USDT-SWAP`, `BNB-USDT-SWAP`, and `XRP-USDT-SWAP` under `data_sol/`, `data_bnb/`, and `data_xrp/`. Their frozen-strategy validation logs are in `results/oot_sol_2026.txt`, `results/oot_bnb_2026.txt`, and `results/oot_xrp_2026.txt`. These datasets were fetched through the reachable OKX regional API host `eea.okx.com`; no strategy parameters were changed.


## Cross-asset portfolio study

Run `python tools/portfolio_diversification.py` to replay frozen breakout strategies across the 2026 BTC, SOL,
BNB and XRP caches. It uses a 60-day lower- and higher-timeframe warm-up, scores only 2026-03-02 through
2026-11-26, disables funding for consistency across instruments, and reports daily-return correlations plus a
static equal-weight portfolio (25% initial capital per instrument, no periodic rebalancing). It also reports
leave-one-asset-out three-instrument portfolios and 60-day rolling pairwise return correlations to expose
single-asset dependence and correlation regime changes. These are descriptive sensitivity checks, not optimized weights.

Outputs:
- `results/portfolio_metrics_2026.csv`
- `results/portfolio_correlation_2026.csv`
- `results/portfolio_rolling_correlation_2026.csv`

The equal-weight portfolio is a research allocation proxy, not a margin-netted multi-instrument account. Funding
is excluded, daily portfolio drawdown is measured from daily sleeve marks, and cross-instrument history is limited
to the available 2026 cache.


## Paper-trading status

Paper trading is **not ready**. The fixed-MMR and current-tier mark-price proxies are not exchange-accurate liquidation models, and the project still lacks order-book fill replay, complete funding coverage and exchange reconciliation. Review [PAPER_TRADING_READINESS.md](PAPER_TRADING_READINESS.md) before considering any demo-account integration. No live execution is implemented.


## OKX mark-price and funding data acquisition

The standalone fetcher `tools/okx_risk_data.py` downloads confirmed historical mark-price candles and settled funding records:

```bash
python tools/okx_risk_data.py --kind mark --inst BTC-USDT-SWAP --bar 15m --start 2026-01-01 --end 2026-12-01 --out data
python tools/okx_risk_data.py --kind funding --inst BTC-USDT-SWAP --start 2026-09-01 --end 2026-12-01 --out data
```

Mark candles are written as `<instrument>_mark_<bar>_<tag>.csv.gz`; funding records as
`<instrument>_funding_<tag>.csv.gz`. The fetcher checks timestamp coverage and missing mark bars, rejects
unconfirmed mark candles and conflicting duplicates, and never synthesizes funding records. OKX documents
historical mark-price candles as available from recent years, while its public funding-rate-history endpoint
only returns up to three months. Thus this tool cannot recover 2025 funding history. It currently downloads
and validates data only; the simulator does **not yet** consume mark-price candles for liquidation triggers.


## Mark-price liquidation research proxy

For strategies that explicitly opt in, set `risk.margin_model: fixed_mmr_mark_candle_proxy`. The reference
`quant_lab` runner then loads `<instrument>_mark_<timeframe>_*.csv.gz` and requires every mark-price candle
timestamp to match the traded execution plan exactly. Fetch the cache with the companion tool, for example:

```bash
python tools/okx_risk_data.py --kind mark --inst BTC-USDT-SWAP --bar 15m --start 2026-01-01 --end 2026-12-01 --out data
```

This proxy uses the mark-price candle low/high to test the fixed-MMR maintenance threshold, but estimates the
liquidation fill using the adverse traded-candle low/high plus configured slippage and liquidation fee. It does
not model OKX tiered maintenance margin, mark-price intrabar path, actual liquidation engine latency, order-book
depth or exact exchange fill price. It is a better trigger input than using last-traded OHLC as a mark-price
substitute, but it is **not exchange-accurate**. VectorBT does not support either margin proxy; run
`python run_all.py --engines quant_lab` for such a config.


## Funding settlement handling

Cached funding records are now applied at their actual UTC `funding_time_utc` values, rather than assuming every
instrument settles only at 00:00, 08:00 and 16:00. The `flat_before_funding` execution window also uses cached
settlement timestamps when a funding cache is available. The standard 00/08/16 schedule remains the fallback
reference for legacy configurations and `cached_with_fallback`.

Funding modes:
- `none`: ignore funding.
- `cached_when_available`: apply available cached settlements; missing data is not charged.
- `cached_with_fallback`: apply cached events and use the configured fallback rate at missing standard 8-hour reference settlements.
- `cached_required`: require a cache containing realised settlement rates (not just estimated fundingRate) and fail the simulation unless the requested window is bracketed by records, timestamps align with bar boundaries, and no gap exceeds eight hours.

For funding-sensitive validation, prefer `cached_required`. Its eight-hour continuity check is a conservative data-integrity gate, not proof that every shorter 1/2/4/6-hour event was captured: a missing 4-hour event can be indistinguishable from a legitimate 8-hour interval in the historical endpoint response. The funding fetcher includes a settlement exactly at the requested `--end` boundary because the simulator can charge funding at the final execution boundary; mark-candle ranges remain end-exclusive. The existing `funding_coverage` metric remains measured against the standard 8-hour reference schedule for non-strict modes. VectorBT reports funding as not modeled and rejects `cached_required`, which it cannot satisfy; use `quant_lab` for funding-sensitive results.


## OKX margin specification snapshots

Fetch current public contract metadata and position tiers for a linear USDT swap:

```bash
python tools/okx_margin_spec.py --inst BTC-USDT-SWAP --td-mode isolated --out data/risk_specs
```

The snapshot includes contract value/multiplier, settlement currency, lot/minimum size, tick size and the selected isolated/cross tier schedule. It is stored as JSON with a retrieval timestamp. The fetcher rejects inverse and non-USDT contracts.

**Important:** OKX's public tier endpoint returns the current schedule, not historical effective dates. The simulator consumes this snapshot only for the explicitly selected isolated tiered-margin proxy; it must not be used to claim historically accurate liquidation results.


## Isolated tiered mark-price liquidation proxy

A research-only model is available as `risk.margin_model: okx_isolated_tiered_mark_proxy`. It requires:
- a matching historical mark-price candle cache;
- a current isolated risk-spec snapshot at `data/risk_specs/{instrument}_isolated_risk_spec.json` (or `risk.margin_spec_dir` relative to the data directory);
- a linear USDT-settled SWAP contract.

The simulator rounds target size down to OKX `lotSz`, selects the tier by contract count, enforces the tier's `maxLever`, uses the tier MMR, tracks isolated margin separately from free account cash, and uses mark prices for unrealised PnL, funding and liquidation triggers. Liquidation fills still use traded-candle OHLC plus configured fees/slippage; there is no order-book replay.

The current public tier snapshot is not historical. Metrics record its retrieval timestamp and explicitly mark it as non-historical. Therefore this model is a **current-rules stress proxy over historical price data**, not historically exact liquidation simulation. The fixed-MMR proxy remains available for comparison. See [MARGIN_MODEL_DESIGN.md](MARGIN_MODEL_DESIGN.md) for the formula and limitations.


## Causal portfolio regime robustness

Run `python tools/portfolio_regime_robustness.py` to segment the frozen cross-asset study by BTC's prior
30-day return direction and prior 30-day realized volatility versus its expanding historical median. Regime
labels are lagged so the scored day's return cannot determine its own regime. The report compares the equal-weight
four-asset basket, the same basket excluding XRP, and each individual asset across trend/volatility regimes.

This is descriptive conditional-performance analysis only. It does not optimize weights, change strategy
parameters, or establish a tradable regime filter. Early observations without sufficient lagged history are
excluded. Output: `results/portfolio_regime_robustness_2026.csv`.


## Reproducible multi-instrument depth study

For the standard BTC/ETH/SOL/BNB comparison, the study runner fetches matching current isolated risk specs,
captures one prospective books5 stream, replays each snapshot at $100, $500 and $1,000 USDT, and writes a
timestamped study folder with raw capture, metadata, per-notional replay CSVs, a summary CSV, report and
SHA-256 provenance manifest:

```bash
python tools/okx_orderbook_study.py --seconds 3600
```

The default run takes about one hour plus metadata/replay time. For a short connectivity smoke test, use
`--seconds 60`; do not treat a short sample as a representative liquidity study. Output is written under
`data/orderbook/studies/<UTC timestamp>/`.

Independently verify a completed study (file hashes, raw capture counts and instrument coverage, replay row
counts, and summary groups) with:

```bash
python tools/validate_orderbook_study.py data/orderbook/studies/<UTC timestamp>
```

The validator is read-only and does not contact OKX or modify study artifacts. The runner reconciles the collector's reported total against
actual JSONL records, records per-instrument snapshot counts in the manifest, rejects unexpected or missing
instruments, and checks every replay row count against the capture total. Any mismatch fails the study rather
than silently producing an incomplete cross-asset comparison.

## OKX order-book capture and depth replay

The public WebSocket collector records prospective `books5` top-five snapshots (no API key required):

```bash
python tools/okx_orderbook.py capture --inst BTC-USDT-SWAP --inst ETH-USDT-SWAP \
  --inst SOL-USDT-SWAP --inst BNB-USDT-SWAP --seconds 3600 \
  --output data/orderbook/major_swaps_books5.jsonl.gz
```

One WebSocket subscription captures all selected instruments into one timestamped gzip JSONL file. Replay
preserves instrument identity, allowing per-instrument analysis.

For an equal-notional comparison, first fetch a current public contract/risk-spec snapshot for each instrument:

```bash
python tools/okx_margin_spec.py --inst BTC-USDT-SWAP --td-mode isolated
python tools/okx_margin_spec.py --inst ETH-USDT-SWAP --td-mode isolated
python tools/okx_margin_spec.py --inst SOL-USDT-SWAP --td-mode isolated
python tools/okx_margin_spec.py --inst BNB-USDT-SWAP --td-mode isolated
python tools/okx_orderbook.py replay --input data/orderbook/major_swaps_books5.jsonl.gz \
  --notional-usdt 1000 --risk-spec-dir data/risk_specs \
  --output results/orderbook_depth_replay_1000usdt.csv
```

The `--notional-usdt` mode uses each snapshot midpoint and its matching saved metadata
(`ctVal`, `ctMult`, `ctValCcy`, `settleCcy`, `lotSz`, and `minSz`) to convert target USDT notional
into contracts. It rounds down to the permitted lot size, rejects orders below minimum size, and records
both target and modeled notional in the output, plus the risk-spec retrieval timestamp and margin mode used.
A small residual below the target is expected due to lot-size rounding. This normalizes starting notional,
not liquidity or execution quality.

Risk-spec files are point-in-time public snapshots, not historical contract metadata or historical tier schedules.
Refresh them before a new capture/replay study and retain the retrieval timestamp. Do not use today's metadata
to claim historically exact contract sizing for older order books.

The fixed `--size-contracts` mode remains available for single-instrument diagnostics. Contract counts are
instrument-specific and are not an equal-notional comparison across BTC, ETH, SOL or BNB.

The replay sweeps marketable orders through visible top-five asks/bids and reports VWAP, fill fraction,
unfilled quantity, quoted spread and slippage versus mid. It is an immediate taker-depth diagnostic, not a
complete execution simulator: top-five depth omits deeper liquidity, queue position, latency, partial fills
over time, hidden/RPI liquidity and market impact caused by the order itself. Captures are prospective and
cannot reconstruct missing 2025 order books. OKX's `books5` channel updates when the book changes; its
nominal cadence does not guarantee a new message every 100ms.


## Clean cross-asset strategy baseline

The clean baseline runner evaluates **every YAML under strategies/** with the current engine and unchanged strategy parameters. It uses the same fixed 2026-03-02 through 2026-11-27 UTC interval, 60 calendar days of indicator warm-up, BTC/ETH/SOL/BNB/XRP datasets, $10,000 starting equity, 100% allocation, 1x leverage, no funding-time forced flat, cached funding when available (zero fallback), and common costs: 5 bp fee + 2 bp slippage per side for base, then 5 bp + 5 bp per side for stress. Margin proxies are disabled; funding coverage is recorded and missing funding is not synthesized.

Run locally:

```bash
python tools/fresh_baseline.py
```

The runner writes a new timestamped CSV under `results/`, retains failed asset/strategy combinations as explicit failure rows, and does not overwrite prior result artifacts. Review `STRATEGY_REGISTRY.md` before proposing a new signal family; weak or redundant hypotheses are recorded there to prevent recreating them. This baseline is a comparative screen, not evidence of future profitability.


### EMA50 / RSI / MACD multi-timeframe family

The `mtf_ema_rsi_macd` signal type uses the standalone causal signal builder and the same shared execution, position-sizing, funding, cost and simulator pipeline as every other family. It supports 1H/15m and 15m/5m pairs, eight frozen core variants (`MTF-A` through `MTF-H`), and one optional overlay per run (`ADX`, `ATR`, `VOL`, or `CCI`). Higher-timeframe values are visible only after their candle closes; signals are decided at the entry candle close and filled at the next entry-timeframe open. The `VOL` overlay requires `vol_contracts`. The family uses the common engine exit layer; no family-specific target or ticker-specific rules are added.
