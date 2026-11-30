# BTC-USDT Strategy Lab (v2)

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
- `signals.py` – indicators, entry/exit state machines, the exit layer and the signal-family registry.
- `strategies/families/` – breakout, mean-reversion and momentum strategies in the four starter roles (fast/slow/conservative/altbias); parameters fixed up front, untuned.
- `strategies/starters/` – the four v1 starters migrated as authored (flat window at the 00:00 settlement); `strategies/starters_noflat/` – same signals without it.
- `tools/starters_report.py` – side-by-side metrics + cost sensitivity for strategy folders (writes `results/starters_report.csv`).
- `tools/consistency_screen.py` – 7-test pass/fail screen across strategy folders.
- `tools/exits_study.py` – ATR stop/trail study on the winners; `tools/monthly_stability.py` – month-by-month returns for strategy folders. Untested scripts.
- `tools/trend_matrix.py` – plan matrix for the EMA family: 15m/5m x with/without 1h bias (5m spans scaled x3). Writes `results/trend_matrix.csv`.
- `tools/turnover_sweep.py` – exploratory sweep of `entry_band` × `min_hold_bars` (in-sample selection; untested script).
- `data/` – cached OKX 5m / 15m / 1H candles and partial funding history (Aug 26 → Nov 27 only).
- `results/<strategy_id>/<engine>/` – `metrics.json`, `trades.csv`, `equity_curve.csv` (marked to market).
- `results/_archive_pre_refactor/` – v1 outputs, kept only for comparison.

## Run
```bash
pip install -r requirements.txt
pytest                      # 164 tests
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

`signals.higher_timeframe.mode`: `trend_follow` (longs need a bullish 1h bias, shorts a bearish one) or `range_only`
(trade only while the 1h EMA gap is within `max_gap`); `require_alignment: false` switches the 1h gate off.
Optional `exits:` `atr_period`, `stop_atr`, `trail_atr`, `max_hold_bars` (bar-close checks, next-open fills).
Volume uses the `vol_contracts` column.

## Config notes
- Unknown, legacy or unsupported keys raise `ConfigError` (nothing is silently ignored).
- `execution.flat_before_funding` is **off** by default; enabling it adds up to 3 round trips per day.
- `costs.funding.mode`: `none` | `cached_when_available` | `cached_with_fallback` (uses `fallback_rate_per_8h`
  where the cache has no data). `metrics.json` reports `funding_coverage`.
- `validation.out_of_sample_fraction` produces `in_sample` / `out_of_sample` blocks. Parameters are not tuned
  on the first block, so treat it as a stability check, not proof of an edge.
- `signals.entry_band` (EMA-gap entry threshold, hysteresis on exit) and `signals.min_hold_bars` cut turnover; both default to 0 (plain crossover).
- `leverage` only scales size; liquidation prices and margin are not modelled (a trade that loses all equity is
  floored at zero). The VectorBT cross-check supports `equity_fraction × leverage ≤ 1`.

## Adding a strategy
Copy the YAML, change `strategy_id` and parameters, run `python run_all.py`. A new signal type needs code in
`build_signals` plus a schema entry; the YAML stays declarative.

## Caveats
Hypothetical backtests on one instrument and one year. Funding cache covers ~28% of settlements. Next-open fills
are taker orders. Re-test fees, slippage and parameters out of sample before any paper or live use.
