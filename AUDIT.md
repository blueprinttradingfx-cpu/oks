# Audit: v1 → v2

## Headline
The shipped v1 result (quant_lab −38.0%, 501 trades) was mostly an artifact of a force-flat rule that only one
engine implemented. The same strategy under one consistent rule set is **−18.2%** (319 trades) with both engines
agreeing to 0.014% on final equity. The signal has a gross edge (+27.8% at zero cost vs buy-and-hold −30.9%) that
costs consume at the default 5 bp fee + 2 bp slippage.

## Findings and fixes
| # | v1 problem | Where | v2 |
|---|---|---|---|
| 1 | `force_flat_at_utc` exited at the 00:00 open and re-entered at 00:15: 189 of 501 trades were artificial. It did not avoid funding (exit lands on the settlement timestamp; 08:00/16:00 never covered). | engine `simulate` | Replaced by `flat_before_funding` (exits the bar *before* each settlement), tested, **off** by default |
| 2 | VectorBT ignored the rule → −38% vs −18% "disagreement" was a config mismatch | vectorbt runner | Both runners replay one shared plan; parity is a tested gate |
| 3 | Config keys never read: `force_flat_before_funding`, `funding`, `leverage`, `pyramiding`, `position_mode`, `out_of_sample_fraction`, `require_alignment` | engine | All implemented or rejected; unknown keys raise `ConfigError` |
| 4 | Equity only moved at exits; max drawdown understated | engine | Marked-to-market every bar |
| 5 | Funding never applied | engine | Modelled with explicit settlement convention + coverage reporting |
| 6 | VectorBT price series `open.shift(-1)`: trades labelled one bar early, equity off by a bar; `freq` hardcoded | vectorbt runner | Fill-bar timestamps; freq from config |
| 7 | Last bar liquidated at close with fees on entry equity; profit factor 0 when no losses | engine | Explicit `end_of_data` exit; fees on fill notional; `null` when undefined |
| 8 | Hardcoded `_2026` data path; unconfirmed candles not filtered; no duplicate check | data layer | Glob by instrument/timeframe; `confirm==1` only; duplicates raise |
| 9 | (found in v2.1) VectorBT runner dropped the re-entry on a same-bar long↔short flip; invisible on the baseline strategy, which never flips directly | vectorbt runner | Flip sent as a single reversing entry; covered by a parity test on a window containing a flip |
| 10 | Manifest pointed at `/home/ubuntu/...`; no Sharpe/exposure/benchmark; no tests | misc | Relative paths; richer metrics; 57 tests (22 mutations checked) |

## Verified as correct in v1 (unchanged behaviour)
Data has no gaps, duplicates or bad OHLC. Higher-timeframe bias uses completed candles only (no lookahead).
Signals fill at the next open.

## v2 results (shipped config, 2026-01-01 → 2026-11-27)
| Run | Net | Max DD (MTM) | Sharpe | Trades |
|---|---|---|---|---|
| quant_lab, funding as cached | −18.21% | −43.24% | −0.49 | 319 |
| vectorbt (no funding) | −18.42% | −43.30% | – | 319 |
| zero costs (gross) | +27.83% | −23.81% | 0.98 | 319 |
| fee 2 bp + slip 1 bp | +5.57% | −32.11% | 0.35 | 319 |
| fee 5 bp + slip 5 bp | −32.48% | −51.92% | −1.11 | 319 |
| `flat_before_funding` on | −61.36% | −71.76% | −2.84 | 820 |

Funding over the 28% of settlements we have data for: +$19 (≈ +0.2 pt). Avoiding it is never worth the turnover.
In-sample (first 70%) −18.8% vs buy-and-hold −20.6%; out-of-sample (last 30%) +0.8% vs −13.0%. Single untuned
config, so this is a stability read only.

## Turnover controls (v2.1)
Added `signals.entry_band` and `signals.min_hold_bars` (tested state machine). A 25-config sweep
(`tools/turnover_sweep.py`) chose on in-sample Sharpe only:

| Config | Trades | Full | In-sample | Out-of-sample | Max DD |
|---|---|---|---|---|---|
| baseline (band 0, hold 0) | 319 | −18.2% | −18.8% | +0.8% | −43.2% |
| selected (band 0.2%, hold 16) | 161 | +16.0% | +3.9% | +11.7% | −29.2% |

At 2 bp + 1 bp costs the selected config returns +32.0%; at a 5 bp + 5 bp stress it still returns +5.4%.
It profits on both sides (long +$620, short +$985) and in 7 of 11 months (baseline 4), but March costs −$2,019.
Caveats: the band is the lever (every hold value at band 0.2% is positive in- and out-of-sample); min-hold
adds almost nothing (hold 0 at the same band: +14.2%). 25 trials on one instrument and one year, in a market that
fell 31%, so treat this as a hypothesis. `strategies/ema_trend_15m_1h_lowturnover.yaml` ships it as a separate,
labelled-exploratory strategy; the baseline YAML is unchanged.

## Walk-forward check (v2.2)
`walkforward.py` re-selects `entry_band`/`min_hold_bars` on each rolling train window (best after-cost Sharpe)
and scores the next unseen window, starting flat each time. Out-of-sample coverage is May 1 → Nov 26 (the first
120 days are training only). 120d train / 30d test, 7 folds:

| | Stitched OOS return |
|---|---|
| selected (re-chosen every fold) | −1.7% |
| baseline (plain crossover) | −13.0% |
| buy-and-hold | −20.7% |

The selected config beat the baseline in 3 of 7 folds and was positive in 3 of 7. A 90d-train variant (8 folds)
gives −3.0% vs −15.8% (baseline), beating it in 5 of 8. What holds up: the band is always selected (0.1–0.3%, never
0 or 0.05%) and it consistently cuts losses versus the plain crossover. What does not: the +16.0% full-year figure
above is flattered by the in-sample Jan–Apr months; out of sample the strategy is roughly flat to slightly negative
net of costs. There is no demonstrated edge yet, only lower cost drag.

## Runner stability pass (v2.3)
Probed engine consistency before running more strategies. Parity held on 5m/15m/1H, with and without flat
windows, and equity curves agree bar by bar (max gap $1.34 on $10k). One defect found and fixed: VectorBT labelled
all flat-window exits `signal` (173 of 278 trades in the probe window). Added: run provenance (data hashes,
library versions), byte-level determinism tests, `--engines`, failure isolation in `run_all.py`, and a
side-by-side summary table. Strategy results were unchanged.

## The four starters (v2.4)
Migrated from the v1 schema; `force_flat_*` became `flat_before_funding` for the 00:00 settlement only (as
authored) plus a no-flat twin. Engine fix found while porting: `funding_hours_utc` also decided which funding
settlements were *charged*, so a flat window on [0] would have silently dropped 08:00/16:00 funding; settlement
hours are now an exchange constant. Added Sortino and turnover metrics. Parity gate passes on all 8 files.

| Strategy | Net (as authored) | Net (no flat) | MDD | Trades | Sharpe | PF | OOS | 2bp+1bp | 5bp+5bp |
|---|---|---|---|---|---|---|---|---|---|
| conservative | −0.2% | **+29.5%** | −23.6% | 121 | 1.01 | 1.23 | +5.3% | +42.6% | +20.4% |
| slow | −33.5% | −10.6% | −38.9% | 197 | −0.18 | 0.93 | +0.8% | +4.7% | −20.5% |
| altbias | −48.6% | −30.1% | −49.8% | 354 | −0.92 | 0.84 | −9.0% | −7.2% | −43.5% |
| fast | −62.4% | −51.6% | −61.0% | 601 | −2.21 | 0.74 | −6.2% | −21.6% | −66.2% |

(MDD, trades, Sharpe, PF, OOS and cost columns are the no-flat variant; buy-and-hold is −30.9%.) Every starter has
a positive gross edge (+12% to +53%); net result tracks trade count almost one-to-one. The authored flat window
costs every starter 8 to 30 points. Caveats: one instrument, one year; the best of eight variants on the same
sample is selection-biased; the OOS column uses fixed, pre-authored parameters (last 30% of the year), not a
walk-forward. All four are one family (EMA trend), so this says little about breakout/mean-reversion/momentum.

## EMA family on the plan matrix (v2.5)
15m and 5m (EMA spans x3 on 5m to keep the same time horizon), with and without the 1h bias, flat window off.
Net return: conservative +29.5 / −12.5 / +35.1 / −5.0; slow −10.6 / −38.0 / −6.7 / −34.3; altbias −30.1 / −50.0 /
−33.0 / −53.5; fast −51.6 / −82.5 / −49.9 / −81.9 (order: 15m bias, 15m none, 5m bias, 5m none). The 1h bias is
the largest single contributor (+20 to +50 points, roughly halves trades); time-scaled 5m behaves like 15m
(116 vs 121 trades for conservative). Not yet built from the plan: ATR stop/trailing/time exits, breakout, mean
reversion, momentum continuation.

## Signal families (v2.6)
New engine pieces (all tested, existing results bit-for-bit unchanged): per-type signal schema with a family
registry (`signals.py`), Donchian breakout, Bollinger+RSI mean reversion, return+volume momentum, a `range_only`
higher-timeframe mode (trade only when the 1h trend gap is small), and an optional exit layer (`exits:` ATR stop,
ATR trailing stop, max-hold time exit; evaluated on bar closes, filled at the next open, no immediate re-entry on a
still-active signal; off in all shipped strategies except the momentum time exits). VWAP is not implemented
(Bollinger is used for the deviation family). Each family has the four roles of the EMA starters: fast, slow,
conservative (slowest settings, stricter/slower 1h bias, volume where the family has it), altbias (faster 1h pair).
Parameters were set up front, not tuned afterwards, but the slower/larger lookbacks were chosen *after* seeing that
slower worked for EMA, so they are not blind. Parity gate passes on all 12 files (full year).

| Strategy | Net | Max DD | Sharpe | Trades | OOS | Gross | Stress 5+5 bp |
|---|---|---|---|---|---|---|---|
| Trend (EMA) / fast | -51.6% | -61.0% | -2.21 | 601 | -6.2% | +12.4% | -66.2% |
| Trend (EMA) / slow | -10.6% | -38.9% | -0.18 | 197 | +0.8% | +17.8% | -20.5% |
| Trend (EMA) / conservative | +29.5% | -23.6% | 1.01 | 121 | +5.3% | +53.3% | +20.4% |
| Trend (EMA) / altbias | -30.1% | -49.8% | -0.92 | 354 | -9.0% | +14.8% | -43.5% |
| Breakout / fast | -59.9% | -68.6% | -3.18 | 478 | -16.5% | -21.6% | -69.9% |
| Breakout / slow | +23.4% | -22.7% | 0.92 | 114 | +9.8% | +44.7% | +15.2% |
| Breakout / conservative | +20.1% | -21.2% | 0.81 | 66 | +4.9% | +31.7% | +15.5% |
| Breakout / altbias | -34.7% | -49.7% | -1.35 | 235 | -1.7% | -9.2% | -43.3% |
| Mean reversion / fast | -48.8% | -49.7% | -4.12 | 448 | -21.1% | -4.1% | -60.9% |
| Mean reversion / slow | -23.4% | -27.1% | -1.57 | 132 | -8.8% | -7.8% | -29.2% |
| Mean reversion / conservative | -1.9% | -7.7% | -0.21 | 21 | +2.6% | +1.0% | -3.1% |
| Mean reversion / altbias | -7.8% | -19.8% | -0.42 | 236 | +5.1% | +28.4% | -20.0% |
| Momentum / fast | -69.5% | -70.8% | -6.05 | 677 | -34.7% | -21.1% | -79.7% |
| Momentum / slow | -35.7% | -41.3% | -2.01 | 259 | -12.1% | -7.5% | -44.9% |
| Momentum / conservative | -10.4% | -22.7% | -0.41 | 136 | -5.3% | +8.4% | -17.4% |
| Momentum / altbias | -52.9% | -53.5% | -3.38 | 482 | -18.8% | -7.4% | -64.7% |

Buy-and-hold: −30.9%. Reading: only the slow end of trend and breakout survives costs; every fast variant loses
(5 to 8x the trades). Mean reversion wins 54–60% of trades with profit factor < 1 and is net-negative everywhere
(altbias is gross +28.4%, +11.4% at 2+1 bp); momentum is gross-negative or thin at every setting. The three
profitable strategies (EMA conservative, breakout slow, breakout conservative) are NOT independent: daily-return
correlation 0.79–0.85 and identical side whenever both are in a position. Mean reversion is the only negatively
correlated stream (−0.19 to −0.35) but loses on its own. One instrument, one year, best of 16: selection-biased.

## Exits and monthly stability (v2.7)
`tools/exits_study.py`: ATR(96) stop / trailing stop on the three profitable strategies (6 variants x 3 = 18
trials). Net return without exits -> with: EMA conservative +29.5 -> stop3 +27.3, stop6 +33.2, trail4 +13.9,
trail8 +1.4; breakout slow +23.4 -> +15.0, +26.3, +7.6, +0.6; breakout conservative +20.1 -> +8.7, -1.3, +1.0, -16.9.
Trailing stops hurt every strategy (they cut winners; trail 4 ATR does cut drawdown, e.g. -21.2% to -8.1%, but at
a large return cost). A 6-ATR stop helped two strategies and badly hurt the third (-21 points), so there is no
consistent gain. Conclusion: do not adopt stops/trails for these. Limits: close-based checks, one ATR period, a
small grid.

`tools/monthly_stability.py` (`results/monthly_stability.csv`): the winners are positive in only 6-7 of 11 months
(EMA conservative +10, +10, -12, +2, +3, +17, -7, +11, -5, -11, +14 percent by month; worst months -12.1% / -7.1% /
-9.9%). Their profit comes from a few strong-trend months (Jan-Feb, Jun, Aug, Nov) and gives back in choppy ones
(Mar, Sep-Oct). Every fast variant is positive in only 1-3 months. This is a lumpy trend-following profile; a
different regime could erase the year.

## Consistency screen (v2.8)
`tools/consistency_screen.py` (`results/consistency_screen.csv`): 7 pass/fail tests per strategy: full-year net > 0,
in-sample > 0, out-of-sample > 0, net > 0 at 2 bp + 1 bp, net > 0 at the 5 bp + 5 bp stress, at least 6 of 11 months
positive, and the 5m version (bar-count parameters x3) net > 0. Exactly three of 16 pass all seven: EMA conservative,
breakout conservative, breakout slow. The best of the rest passes 3 of 7 (EMA slow), then 2 (mean-reversion altbias).
The tests are not independent (same year, same trades under different costs, the 5m run is the same idea rescaled)
and the three passers are highly correlated, so this is a necessary screen, not evidence of a persistent edge.

## Drawdown profile of the three passers (v2.9)
`tools/drawdown_report.py`. Max drawdown (open-marked): EMA conservative -23.6% (Feb 6 -> Apr 7, recovered Jun 25),
breakout slow -22.7% (Feb 6 -> May 26, never recovered), breakout conservative -21.2% (Aug 21 -> Nov 9, recovered Nov
21); buy-and-hold -42.9% (never recovered). Marking each held bar at its adverse extreme adds only 0.1-0.2 points; the
5 bp + 5 bp stress deepens it to -23.0% / -24.8% / -24.8%. They spend 54-62% of the year at least 10% below a prior
peak and 8% (0% for breakout conservative) at least 20% below. Equity peaks were front-loaded: breakout slow has not
made a new high since Feb 6 (293 days), and all three finish 7-9% below their latest peak. Unlevered notional only;
leverage would scale these and liquidation is not modelled.

## Out-of-time test, prepared (v2.10)
No unseen-period data is in the package and the build sandbox cannot resolve www.okx.com or Binance hosts (GitHub
works). Added `okx_fetch.py` (tested offline: parsing, backwards pagination, gap/tail/start checks, file layout that
`load_data` reads) and `tools/out_of_time.py` (frozen strategies, no parameter changes, no funding for old periods).
Smoke test on the 2026 data reproduces the known results exactly (+29.5% / +23.4% / +20.1%). Run order:
`python okx_fetch.py --start 2025-01-01 --end 2026-01-01 --out data_oot` then
`python tools/out_of_time.py --data-dir data_oot --start 2025-01-01 --end 2026-01-01`. The first ~2 weeks of the
period are indicator warm-up (flat), as in the 2026 runs.

## Profit-lock exit (v2.11)
Goal: lower drawdown on the three passers without paying for it in return. Tested on the signal layer (not sizing): trend-strength
gate, loss-streak pause, volatility-shock flat, equity-drawdown breaker (flat / half size), volatility-scaled sizing, chop (efficiency
ratio) gate and a profit lock. Sizing and breaker overlays only trade return for drawdown roughly one for one (return/drawdown stays
about 1.0-1.2); the chop gate, streak pause and shock rule were worse on at least two of three strategies. The profit lock (`exits.giveback_atr`
/ `exits.giveback_frac`, `signals.apply_exits`, 4 new test cases + validation cases) was the only change that improved both.
Setting shipped: ATR(96) period, trigger 4 ATR (about +1.1% since ATR(96) is the average 15m bar range, ~0.28% of price), give back 35%.
Net / max drawdown, baseline -> lock: EMA conservative +29.5% / -23.6% -> +45.8% / -20.2%; breakout slow +23.4% / -22.7% -> +41.5% /
-16.9%; breakout conservative +20.1% / -21.2% -> +22.4% / -12.7%. Out-of-sample block: +5.6 / +10.1 / +5.3% -> +11.5 / +27.4 / +7.6%.
5+5 bp stress net stays positive for all three; win rate rises from about 1/3 to 50-62%; time spent >=10% below a prior peak falls from
54-62% to 6-28%. Both engines agree (parity gate OK, equity diff < 0.02%).
Robustness (`tools/giveback_grid.py`, `results/giveback_grid.csv`, 28 cells per strategy): for triggers >= 3 ATR and give-back 35-50% both EMA
conservative and breakout slow improve over baseline on return and drawdown across the whole block (a plateau, not a spike); breakout conservative
keeps return about flat with drawdown -12% to -16%. Triggers of 1-2 ATR and a 25% give-back are too tight and lose money. 
Why it is not just "a trailing stop": the earlier trailing-stop study (v2.7) trailed from the first bar of every trade; this exit is inactive until
a real move exists and then gives back a share of the gain, not a fixed distance. Correction to v2.7: ATR(96) is a 15m bar range, not a daily range.
Limits: the idea was chosen after seeing the first results (84 grid trials + about 9 earlier mechanic trials), one instrument and one year, and
the unlevered notional only. The shipped cell is a central one, not the best (best cells reach about +50%). Run `tools/out_of_time.py` on
unseen data before trusting it; this is a screen, not evidence of a persistent edge.

## Profit lock: walk-forward and re-entry (v2.12)
Walk-forward (`tools/giveback_walkforward.py`, 120d train / 30d test / 30d step, 7 test windows, pick the best of the 28 cells by train
return/drawdown, score on the next unseen window). Compounded test return, walk-forward pick / fixed 4-0.35 / no lock: EMA conservative
+16.8% / +33.6% / +19.3%; breakout slow +26.0% / +46.8% / +15.6%; breakout conservative +2.4% / +5.5% / +12.3%. The picks move around
(trigger 1-6, give-back 25-65%), i.e. re-optimising the lock window by window does not work: do NOT re-tune it. Worst in-window drawdown with
a lock (pick or fixed) is lower than without in all three (-9.4/-6.9/-6.6% vs -15.3/-9.1/-10.1% for the pick), so the drawdown benefit is the
more robust part. The fixed-cell column is optimistic (4/0.35 was looked at on the same year) and breakout conservative gave up return in
these windows (+5.5% vs +12.3%). Net: drawdown reduction looks real here, the return gain is NOT confirmed.
Re-entry after a lock exit (`tools/reentry_study.py`, rejected): re-entering on a fresh 48/96/192-bar closing extreme roughly doubles trades and
worsens drawdown on 2 of 3 (EMA conservative +45.8% / -20.2% -> -13.5% / -40.8% at N=96; breakout slow +41.5% / -16.9% -> +16.4% / -27.8%);
only breakout conservative gained net return (+22.4% -> +37.4%) but with a deeper drawdown (-12.7% -> -22.6%). Not adopted.
Out-of-time (BTC 2025) and second-instrument (ETH) tests could not be run in the build sandbox (exchange hosts blocked): `run_validation.sh`
runs all three, `tools/out_of_time.py` now takes `--inst` and includes the v3 strategies. Smoke test on the 2026 data reproduces the known numbers.

## Open items
- Exchange-accurate liquidation using mark-price candles, instrument-specific risk tiers, maintenance-margin ladders and exchange liquidation fees. The new fixed-MMR candle proxy is not a substitute.
- Limit-order fills, maker queue position, non-fills, partial fills, spread variation and market impact; OHLC data cannot reconstruct these.
- Complete funding history (the BTC cache is partial and the ETH cache used in the holdout has no funding file).
- Exchange-aware multi-instrument margin/netting, dynamic weights and a longer multi-year cross-asset sample; the new study is fixed-weight, funding-disabled and does not model cross-margin.
- A paper-trading harness with live market data and realistic order/fill simulation. No live trading is enabled or recommended.

## Validation methodology correction (2026-12)

The v2.12 profit-lock walk-forward figures above were produced by slicing full-period equity curves. They are **superseded and must not be used as validation evidence**: parameter selection was not followed by an independent simulation with reset exit state, and per-window drawdown was reset at the window boundary.

The revised `tools/giveback_walkforward.py` now:
- calculates causal raw signals and ATR from available history;
- selects each profit-lock cell using only the training window;
- simulates each train and test window independently from flat with fresh equity;
- restarts the stateful exit overlay at each fold boundary;
- compares the selected cell with fixed 4/0.35 and no-lock controls;
- reports compounded fold-reset test returns and drawdown of the stitched fold-equity series.

This is a **fold-reset validation experiment**, not a continuous deployable portfolio: each test fold closes at its final bar and starts the next fold flat. The previous v2.12 return and drawdown figures are not comparable to the corrected method. Corrected results have now been regenerated and are recorded below.

### Out-of-time boundary correction

`tools/out_of_time.py` now requires pre-test warm-up candles (60 days by default), computes causal indicators using warm-up plus test history, and resets the execution portfolio and stateful exit overlay at the test start. Both lower- and higher-timeframe histories must cover the warm-up, both series must be contiguous, and the requested test interval must be complete. Only test-period candles are scored. It fails explicitly when required history is missing; it no longer treats an under-warmed run as valid.

**2025 data availability:** the requested 2025 OKX history could not be retrieved. No 2025 OOT result is claimed, and no other year is substituted for it. The existing 2026 caches begin at the start of 2026, so they cannot provide a full 60-day warm-up for a January 2026 OOT start. A later 2026 test start may be used only when its required pre-test history is present.

### Verification status

Regression tests cover fold boundaries, flat-start test execution, causal raw signals, ATR(96) profit-lock behavior, lower/higher-timeframe warm-up, contiguous data and complete test-period coverage. GitHub Actions run 46598961435 (source commit f7aba28) passed the full regression suite, corrected BTC walk-forward and warmed ETH cross-instrument validation. Dependencies are pinned to the tested versions in requirements.txt.

### Corrected BTC fold-reset walk-forward results

120-day training / 30-day test / 30-day step; seven test folds. Returns compound the fold test equity. Drawdown is measured on the stitched full test-period equity paths, including intra-fold troughs.

| Strategy | Variant | Compounded test return | Stitched max DD | Positive folds |
|---|---|---:|---:|---:|
| EMA conservative | Walk-forward pick | +2.4% | -18.2% | 2/7 |
| EMA conservative | Fixed 4/0.35 | +32.0% | -21.0% | 4/7 |
| EMA conservative | No lock | +19.1% | -22.8% | 4/7 |
| Breakout slow | Walk-forward pick | +26.0% | -10.5% | 4/7 |
| Breakout slow | Fixed 4/0.35 | +46.8% | -13.1% | 4/7 |
| Breakout slow | No lock | +15.6% | -19.1% | 4/7 |
| Breakout conservative | Walk-forward pick | +2.4% | -13.4% | 3/7 |
| Breakout conservative | Fixed 4/0.35 | +5.5% | -12.4% | 3/7 |
| Breakout conservative | No lock | +12.3% | -21.2% | 4/7 |

Interpretation: re-optimizing the exit parameters every fold does not beat the fixed cell on return. The profit lock reduces stitched drawdown versus no-lock in all three strategies, but the return benefit is strategy-dependent. The fixed 4/0.35 cell was already examined on this same year, so its result is not independent evidence and is likely optimistic.

### ETH cross-instrument holdout

Test period 2026-03-02 through 2026-11-26, with 60 days of warm-up and nine scored months. ETH was not used for strategy tuning; this is a cross-instrument holdout, **not** a 2025 temporal out-of-time test.

| Strategy | Net | Max DD | Sharpe | Trades | 5bp fee + 5bp slippage stress | Positive months |
|---|---:|---:|---:|---:|---:|---:|
| Breakout slow + profit lock | +13.3% | -24.8% | 0.71 | 94 | +7.1% | 6/9 |
| Breakout conservative + profit lock | +1.4% | -24.6% | 0.20 | 58 | -2.1% | 4/9 |
| Breakout slow baseline | -15.3% | -30.6% | -0.43 | 94 | -20.0% | 4/9 |
| Breakout conservative baseline | -12.4% | -32.2% | -0.31 | 58 | -15.4% | 3/9 |
| EMA conservative + profit lock | -14.0% | -32.0% | -0.45 | 117 | -19.9% | 4/9 |

ETH buy-and-hold returned -12.9%. The ETH cache has no funding-history file, so this run did not charge funding; this is a limitation and can bias net returns. One additional instrument and one period are not enough to establish a durable edge.

Raw outputs: `results/giveback_walkforward_corrected.csv` and `results/oot_eth_2026_warmed.txt`.

No 2025 performance result is claimed.


## Execution-risk pass (2026-12)

### Fixed-MMR candle liquidation proxy

The engine now supports optional `risk.margin_model: fixed_mmr_candle_proxy`. It checks the adverse traded-candle low for longs / high for shorts against account equity and a configurable fixed maintenance-margin rate. A liquidation closes at that adverse candle extreme plus configured slippage, charges the normal exit fee plus `costs.liquidation_fee_rate`, preserves any remaining account equity, and stops further trading. Actual exposure metrics use the position path that was really held, including liquidation exits.

Leverage above 1 is now rejected unless an explicit margin model is selected. The VectorBT runner refuses this model rather than claiming parity it cannot provide.

**This is a deliberately simplified proxy, not an OKX liquidation implementation.** It does not use mark-price candles, tiered maintenance-margin rates, position notional brackets, account mode, risk offsets, liquidation-price formulas, or exchange-specific forced close mechanics. Candle high/low can differ materially from the exchange mark price. The fixed rates must not be interpreted as verified OKX parameters. Use unlevered sizing until instrument-specific exchange rules and mark-price data are integrated.

### Execution-cost sensitivity

`tools/execution_cost_sensitivity.py` replays frozen execution plans under increasing fixed fee and adverse-slippage scenarios. It does not change signals or strategy parameters. This measures sensitivity to taker cost assumptions, but it is not a spread or market-impact model.

OHLC data alone cannot establish maker fill probability, order-book depth, queue priority, partial fills, or adverse selection. Those remain open requirements before any paper-trading or live-execution claim.


### BTC execution-cost sensitivity results

Frozen 2026 BTC execution plans replayed with five fee/slippage assumptions (basis points per side). These are full-period sensitivity runs, not independent out-of-time evidence.

| Strategy | 5bp fee / 2bp slip | 5bp / 5bp | 5bp / 10bp | 10bp / 20bp | 10bp / 30bp |
|---|---:|---:|---:|---:|---:|
| EMA conservative + giveback | +45.8% | +35.6% | +20.1% | -16.5% | -34.5% |
| EMA conservative baseline | +29.5% | +20.4% | +6.7% | -25.9% | -41.9% |
| Breakout slow + giveback | +41.5% | +32.2% | +18.0% | -16.2% | -33.3% |
| Breakout slow baseline | +23.4% | +15.2% | +2.8% | -27.0% | -42.0% |
| Breakout conservative + giveback | +22.4% | +17.6% | +10.1% | -9.7% | -21.0% |
| Breakout conservative baseline | +20.1% | +15.5% | +8.1% | -11.3% | -22.2% |

The giveback variants retain positive full-period returns through the 5bp fee / 10bp slippage scenario, but all six variants turn negative at 10bp fee / 20bp slippage. The edge is therefore sensitive to execution quality. Funding coverage is only 28.1% of settlements, so these figures are not complete net-of-funding estimates.

Raw output: `results/execution_cost_sensitivity.csv`. The slippage inputs are fixed adverse fill assumptions, not observed spreads or market impact.


## Cross-asset portfolio study (2026)

`tools/portfolio_diversification.py` evaluates frozen slow and conservative breakout variants across BTC, SOL, BNB and XRP. Each instrument has its own 60-day lower/higher-timeframe warm-up; scoring is 2026-03-02 through 2026-11-26. Funding is disabled in every sleeve so missing/partial funding caches do not create inconsistent cross-asset comparisons.

The portfolio proxy allocates 25% of initial capital to each independent strategy/instrument sleeve and holds those weights without periodic rebalancing. Daily return correlations are calculated from normalized sleeve equity curves. This is not a multi-instrument margin account: there is no cross-margin/netting, dynamic risk weighting, funding, or intraday portfolio-level drawdown aggregation.

CI run 46601753606 passed the regression suite and all four research runners. Results are recorded in `results/portfolio_metrics_2026.csv` and `results/portfolio_correlation_2026.csv`.

### Static equal-weight portfolio results

| Frozen strategy | BTC | SOL | BNB | XRP | 4-asset return | Daily MDD | Daily Sharpe |
|---|---:|---:|---:|---:|---:|---:|---:|
| Breakout slow + giveback | +33.5% | +11.5% | +7.3% | -38.9% | **+3.4%** | -12.0% | 0.33 |
| Breakout slow baseline | +7.2% | +3.9% | -9.7% | -22.6% | -5.3% | -17.4% | -0.11 |
| Breakout conservative + giveback | +4.4% | -2.5% | -7.8% | -28.5% | -8.6% | -15.7% | -0.88 |
| Breakout conservative baseline | +1.7% | +17.1% | -17.5% | -13.7% | -3.1% | -20.5% | -0.02 |

The slow breakout giveback portfolio was positive (+3.4%) and had lower daily drawdown than its baseline in this period. However, XRP lost 38.9%, which erased much of the gains from BTC, SOL and BNB. The conservative giveback portfolio underperformed its baseline despite having lower average cross-asset correlation.

### Average off-diagonal daily return correlations

| Strategy | Average pairwise correlation |
|---|---:|
| Breakout slow + giveback | 0.323 |
| Breakout slow baseline | 0.561 |
| Breakout conservative + giveback | 0.238 |
| Breakout conservative baseline | 0.553 |

Lower correlation did not automatically translate into better returns: the conservative giveback portfolio had the lowest average correlation but still lost 8.6%.

Interpretation limits: only nine months of 2026 data; funding disabled; fixed 25% initial sleeve weights; no periodic rebalancing, cross-margin/netting or intraday portfolio liquidation. This is a useful diversification screen, not a validated multi-asset trading portfolio and not a 2025 temporal out-of-time test.


## OKX risk-data acquisition pass (2026-12)

Added `tools/okx_risk_data.py` to fetch:
- Confirmed mark-price OHLC candles from `/api/v5/market/history-mark-price-candles`, with exact requested bar coverage and gap checks.
- Settled funding records from `/api/v5/public/funding-rate-history`, preserving both `fundingRate` and `realizedRate`.

The mark-price endpoint is documented by OKX as providing historical candles from recent years. The funding-history endpoint is explicitly limited to up to three months. Consequently, no 2025 funding series can be reconstructed from that endpoint. The fetcher fails when the requested funding start is outside the returned history; it does not backfill missing settlements with zero.

**Follow-up implementation:** the optional `fixed_mmr_mark_candle_proxy` now consumes these mark-price files and tests the maintenance threshold against mark-price OHLC. The simulated liquidation fill is still approximated using the adverse traded-candle extreme plus configured slippage and liquidation fee. It remains a fixed-MMR proxy, not OKX tier/account-aware liquidation. Funding ingestion remains optional in existing strategy configs; the new cached_required mode is available for runs that must fail closed when the cache is missing or incomplete. The next implementation must add strict funding-completeness modes and exchange-calibrated maintenance tiers / execution replay before any updated performance claims are generated.


## Mark-price liquidation proxy implementation

The optional `fixed_mmr_mark_candle_proxy` requires a confirmed mark-price cache aligned one-for-one with the traded execution plan. Mark low/high trigger the fixed-MMR threshold; traded low/high provide the adverse fill estimate. The reference runner loads the cache automatically, includes its SHA-256 in run provenance, and fails closed if any expected timestamp is missing. The VectorBT runner explicitly rejects both margin proxies.

This improves the trigger input but does not provide exchange-accurate liquidation: MMR remains a user-supplied constant, and fills are OHLC approximations without mark-price intrabar path, order-book depth, liquidation latency or tier transitions. No performance results have been regenerated or re-labelled on this branch.


## Dynamic funding settlement and strict coverage pass

The engine now applies cached realised funding at each record's actual `funding_time_utc`, so 1/2/4/6-hour settlements are no longer ignored by the simulator. The default 00/08/16 UTC schedule remains the reference for legacy coverage reporting and fallback rates. When a cache is present, `flat_before_funding` also uses its actual settlement timestamps; cached_with_fallback additionally keeps the configured standard fallback schedule.

Added `cached_required`: it requires a non-empty cache with realised settlement rates (not merely estimated fundingRate), checks finite rates and ordered unique UTC timestamps, requires settlement records to bracket the simulated period within the maximum eight-hour interval, rejects gaps over eight hours, and requires events inside the period to align with execution bar boundaries. It reports full validated coverage only after these checks. The fetcher now includes a settlement exactly at the requested end boundary, since the simulator can charge at its final execution boundary.

**Known data limitation:** the historical funding endpoint does not provide a separate authoritative expected-settlement schedule for every historical interval change. A missing 4-hour settlement can appear as an 8-hour gap, which is indistinguishable from a legitimate 8-hour interval using the returned records alone. Thus cached_required is a strict maximum-gap integrity gate, not proof that every shorter interval event was captured. The default strategy configs remain unchanged and continue to use cached_when_available / none as before; use cached_required for funding-sensitive studies when a sufficiently complete cache is available.


## OKX contract and position-tier snapshot pass

Added `tools/okx_margin_spec.py` to fetch the public SWAP instrument specification and current isolated/cross position-tier schedule. It validates that the instrument is a live linear USDT-settled swap and records contract value/multiplier, lot/minimum size, tick size, tier thresholds, MMR, IMR and maximum leverage. Snapshots are timestamped JSON under `data/risk_specs`.

This is a data-acquisition milestone only. The simulator does not yet consume these snapshots. OKX's public tier endpoint does not expose historical effective dates, so the current schedule cannot be treated as the historically correct tier table for old backtests. The next engine milestone must implement contract-size rounding, tier selection and isolated-margin accounting before any tiered liquidation claims are made.


## Isolated tiered liquidation proxy pass

Added `okx_isolated_tiered_mark_proxy`. It requires matching mark OHLC and a current isolated risk-spec snapshot. Entry notional is converted to contracts using `ctVal * ctMult * entry_price`, rounded down to `lotSz`, and assigned to the highest matching tier at shared boundaries (conservative MMR). The tier's `maxLever` is enforced. Liquidation uses mark-price OHLC, selected tier MMR and isolated margin balance; funding and unrealised PnL are marked using mark prices. Liquidation fills remain traded-candle OHLC estimates.

Trade rows now record contract count, selected tier and MMR. Metrics record the risk-spec retrieval time and `margin_spec_historical=false`. The current tier schedule is not historically versioned, so this is only a current-rules stress proxy over historical prices. It is not an exchange-accurate liquidation engine, and no paper-trading readiness claim is made.


## Current margin-model status (2026-12-01)

The earlier fixed-MMR assessment above describes the legacy proxy. The repository now also has an opt-in
`okx_isolated_tiered_mark_proxy` that consumes timestamped current OKX linear-USDT instrument metadata and
isolated position tiers, rounds contract quantity to `lotSz`, enforces `minSz`, tier `maxLever` and `imr`,
tracks isolated margin separately from free account cash, and uses mark-price candles for unrealised PnL,
funding and liquidation triggers. Estimated liquidation fills still use traded-candle OHLC and configured costs.

This does **not** make historical liquidations exact: the public tier endpoint supplies the current schedule,
not historical effective dates. The model also omits cross/portfolio margin, collateral haircuts, partial
liquidation, ADL, exchange latency and order-book execution. See `MARGIN_MODEL_DESIGN.md` and
`PAPER_TRADING_READINESS.md`. The paper-trading status remains **NOT READY**.


## Causal portfolio regime robustness experiment (2026-12-02)

Added `tools/portfolio_regime_robustness.py` and regression tests for causal regime labels and regime-sliced
portfolio metrics. It segments frozen BTC/SOL/BNB/XRP sleeve returns using only prior information: the sign of
BTC's trailing 30-day return and trailing 30-day realized volatility relative to its expanding historical median.
It reports the four-asset equal-weight basket, the same basket excluding XRP, and individual sleeves by regime.

The regime classifier is lagged; the scored day's return cannot influence that day's classification. The report
is descriptive and does not optimize parameters or allocations. The workflow contains a report-generation step,
but it is manual-dispatch only and is not automatically run on commits. No new performance result is claimed until
the owner explicitly runs the workflow.

Direct-to-main workflow note (superseded 2026-12-02): automatic push and pull-request workflow triggers have been disabled at the owner's request. The workflow is now manual-dispatch only to conserve GitHub Actions minutes on the Free tier. Do not describe new commits as CI-validated unless the owner explicitly runs the workflow.


## Prospective OKX order-book capture and depth replay (2026-12-02)

Added `tools/okx_orderbook.py` to capture public OKX `books5` top-five snapshots over WebSocket and replay
fixed-size marketable orders through visible aggregated levels. The replay reports bid/ask spread, buy/sell
VWAP, fill fraction, unfilled contracts and slippage versus mid. Added deterministic parser, validation and
depth-sweep tests, and pinned `websocket-client` for the collector.

This is a prospective data collection step, not a historical data recovery: it cannot fill the missing 2025
order-book history. The top-five snapshot is insufficient to model full-depth impact, queue priority, maker
fills, latency, hidden/RPI liquidity or order-induced book response. It must not be treated as a calibrated
execution simulator. The existing fixed-bps cost stress remains the fallback until sufficient timestamped
captures are accumulated and compared with actual fills. Automated test execution for this direct-to-main
change remains pending; no local test pass is claimed.

Official feed note: OKX documents `books5` as a public top-five snapshot feed with updates when the book
changes; the 100ms interval is a nominal publication cadence, not a guarantee of a new message every 100ms.


## Multi-instrument order-book capture extension (2026-12-02)

Extended the prospective `books5` collector to subscribe to multiple linear USDT swaps on one public WebSocket connection. The CLI accepts repeated `--inst` arguments and stores all instrument snapshots in one gzip JSONL stream; replay retains instrument identity for downstream per-symbol grouping. Added a regression test for multi-instrument subscription parsing. A follow-up hardens replay by validating instrument identity, timestamp, book ordering/crossing, midpoint and spread against the captured levels before calculating slippage. Added malformed-snapshot regression tests. The replay's fixed contract count is instrument-specific because contract values and multipliers differ; it must not be used as an equal-notional cross-asset comparison. No CI run is claimed: workflow triggers are manual-only at the owner's request, and these changes have not been validated by a new Actions run.


## Metadata-aware notional order-book replay (2026-12-02)

Added `--notional-usdt` sizing to the prospective OKX order-book replay. It loads the matching
`<instId>_isolated_risk_spec.json` file generated by `tools/okx_margin_spec.py`, validates linear
USDT settlement and base-currency contract denomination, computes per-contract quote notional from the
snapshot midpoint and `ctVal * ctMult`, then rounds the target quantity down to `lotSz`. It rejects
missing/mismatched metadata, unsupported contract types, invalid sizing fields and targets below `minSz`.
CSV output records target and modeled order notional alongside contract count and execution metrics, as well
as the risk-spec retrieval timestamp and margin mode for provenance.

This produces comparable starting USDT exposure to within one contract lot; it does not make liquidity
comparable, and does not normalize for fees, funding, leverage or market impact. Risk specs are current
point-in-time snapshots, not historical metadata. For historical replay, the metadata must be captured
alongside the book data; current contract specs must not be retroactively presented as historical truth.
Added deterministic tests for lot rounding, target residual, unsupported/mismatched metadata and minimum
order size. No Actions workflow was run; validation remains pending by owner choice.



## Order-book replay workflow regression coverage (2026-12-02)

Added end-to-end unit coverage around `replay_file`, beyond the existing parser, depth sweep and contract-sizing
helper tests. The new cases exercise fixed-contract CSV output, equal-notional replay with a matching current
risk-spec file and provenance columns, missing-spec errors with capture-row context, malformed JSONL input and
empty captures. The fixtures use synthetic snapshots only; they do not represent observed market conditions.

These tests were added directly to `main`. They have **not** been executed in this environment, and no GitHub
Actions workflow was triggered, consistent with the owner's Free-tier usage constraint. The previously supplied
281-pass report applies to commit `2e7373d` and predates these four additional tests; it must not be reported as
validation of this new commit.


## Reproducible prospective multi-instrument depth study (2026-12-02)

Added `tools/okx_orderbook_study.py` as a single-command orchestration layer for the prospective execution
data milestone. It fetches current isolated public risk specs for BTC-USDT-SWAP, ETH-USDT-SWAP,
SOL-USDT-SWAP and BNB-USDT-SWAP; captures a common books5 stream; replays equal $100, $500 and $1,000
USDT notionals; and writes per-instrument summary statistics, a Markdown report and SHA-256 provenance
manifest under a timestamped study directory. The study aborts if any selected instrument has no captured
snapshots, rather than silently comparing an incomplete universe.

The summary reports mean quoted spread, buy/sell median and p95 visible-book slippage, mean fill fraction
and full-fill rate. Slippage excludes fees, funding, latency and market impact. The data remain prospective,
top-five only and descriptive. The script has deterministic unit coverage for grouping and summary metrics.
No live collection was run from this repository-editing session, no result is claimed, and no Actions workflow
was triggered. The supplied 281-pass report predates these additions; the new tests remain unexecuted here.


## Order-book study integrity hardening (2026-12-02)

Hardened the study runner's input and output checks. Requested notionals must be finite and positive, and
non-finite slippage observations are excluded from percentile calculations. Before replay, the runner parses
the gzip JSONL capture, rejects malformed/non-object records and unexpected instruments, reconciles the
actual record count with the collector's returned count, and verifies that every selected instrument appears.
The manifest now records per-instrument snapshot counts. Each notional replay must produce exactly one row
per captured snapshot or the study fails. Regression tests cover non-finite inputs and capture count/universe
mismatches. These tests have not been executed in this editing session; no CI workflow was triggered.


## Independent completed-study validator (2026-12-02)

Added `tools/validate_orderbook_study.py` to independently check a completed study directory without network
access or modifying its artifacts. It verifies risk-spec, capture, replay and summary SHA-256 hashes; parses
the gzip JSONL capture; checks total and per-instrument snapshot coverage; reconciles every replay's row
count and per-instrument coverage; validates the summary's complete instrument/notional group matrix; and
rejects artifact paths that escape the study directory. Added fixture-based tests for a valid study, capture
hash mismatch, replay row-count mismatch and path traversal. No test execution or CI run is claimed.


## Breakout entry optimization experiment (prepared, not yet run)

Added `tools/breakout_entry_walkforward.py` as a separate research runner. It preserves
`strategies/giveback/breakout_slow.yaml` and its 4 ATR / 35% profit-lock setting unchanged.
The runner tests a predeclared 54-cell entry grid (Donchian entry/exit lookbacks, 1h EMA
pairs and optional volume confirmation), selects parameters on each 120-day training fold,
and evaluates the next 30-day test fold from flat. The lock itself is held fixed to avoid
re-tuning a setting already selected after inspecting the 2026 sample.

Each test fold reports the walk-forward-selected candidate, the frozen benchmark entry
parameters with the lock, the frozen entry parameters without the lock, and the selected
candidate under 5 bp fee + 5 bp slippage per side. It runs BTC, SOL, BNB and XRP by default;
XRP remains a stress asset rather than being silently dropped. The runner records input
file hashes and the funding mode. The available funding caches are incomplete, so
`cached_when_available` does not mean all historical settlements were charged.

The experiment is **not yet executed**. Run locally:

```bash
python -m pytest -q tests/test_breakout_entry_walkforward.py
python tools/breakout_entry_walkforward.py
```

Outputs are written to `results/breakout_entry_optimization/`. No CI workflow is
triggered. Results must be reviewed for fold consistency, asset dependence, stress-cost
survival and parameter stability before any strategy configuration is changed.


## First breakout entry walk-forward results (2026-12-02)

Results were committed in `53c1847` under `results/breakout_entry_optimization/`.
Initial read:
- BTC: adaptive selection +6.19% / -14.87% stitched OOS DD; fixed benchmark entry
  +46.76% / -13.08%; adaptive underperformed materially.
- SOL: adaptive +12.59% / -12.10%; fixed benchmark +11.27% / -20.96%.
- BNB: adaptive +7.71% / -10.59%; fixed benchmark +12.38% / -14.59%.
- XRP: adaptive -7.72% / -34.38%; still a poor fit.
- Adaptive selected under 5bp fee + 5bp slippage per side: BTC +1.58%, SOL +8.82%,
  BNB +2.66%, XRP -11.57%.

The result does not justify replacing the fixed BTC benchmark. SOL is the most interesting
adaptive candidate; BNB has a lower-DD trade-off. However, six of 28 training folds had no
eligible candidate (all candidates had negative return, insufficient trades or >30% DD).
The original selector still picked one of the rejected candidates by tie-break, which
misrepresented a failed training window as an optimized pick. This was corrected in
`tools/breakout_entry_walkforward.py`: such folds now fall back to the fixed benchmark
entry settings and are labelled `benchmark_fallback_no_valid_training_candidate`.
The existing committed result files predate this correction and must be regenerated before
using adaptive OOS summaries.

Important limitations:
- The stress test was applied to the adaptive selection only, not the fixed benchmark.
- BTC has a funding cache but coverage is incomplete; SOL, BNB and XRP have no funding
  files in the recorded fingerprints. Missing funding is therefore not charged.
- This is one year of 2026 candles, seven overlapping rolling train/test folds, and not
  independent market-regime evidence. The overlapping training windows and repeated
  candidate search can still overfit.
- No strategy YAML was changed and no live deployment is recommended.

After the selector correction, rerun:

```bash
python -m pytest -q tests/test_breakout_entry_walkforward.py
python tools/breakout_entry_walkforward.py
```

Then compare the regenerated outputs. Also run the fixed benchmark under the same stressed
cost assumptions before ranking it against adaptive selection.


## Corrected breakout entry walk-forward rerun (2026-12-02)

The regenerated result files now reflect the no-eligible-candidate fallback correction. Across 28 asset/fold
training windows, 22 selected an eligible candidate and 6 fell back to the frozen benchmark (BTC 0,
SOL 1, BNB 2, XRP 3). The fallback counts are visible in `fold_picks.csv`.

Updated stitched OOS results:
- BTC adaptive +6.19% / -14.87% DD versus fixed benchmark +46.76% / -13.08%.
- SOL adaptive +48.71% / -11.62% DD versus fixed benchmark +11.27% / -20.96%.
- BNB adaptive +8.99% / -10.44% DD versus fixed benchmark +12.38% / -14.59%.
- XRP adaptive -13.48% / -33.47% DD versus fixed benchmark -26.85% / -38.60%.

SOL is the strongest adaptive candidate in this run: 5/7 positive test folds, and its selected settings
cluster around 96-120 entry bars, 72 exit bars, 50/200 higher-timeframe EMAs and no volume filter.
This is an encouraging parameter-stability observation, not proof of a durable edge. The selected SOL
strategy's existing 5bp fee + 5bp slippage stress result is +43.49% / -12.13% DD. BTC remains clearly
better with the fixed benchmark in this sample. XRP remains unsuitable as a default sleeve.

Matched-cost rerun completed in commit `429cb7e`. Both the selected candidate and fixed benchmark now receive
an additional 5bp fee + 5bp slippage per side. Stressed stitched OOS results:
- BTC selected +1.58% / -15.91% DD; fixed benchmark +40.59% / -14.17% DD.
- SOL selected +43.49% / -12.13% DD; fixed benchmark +6.16% / -21.30% DD.
- BNB selected +3.88% / -12.21% DD; fixed benchmark +7.25% / -15.46% DD.
- XRP selected -17.04% / -34.79% DD; fixed benchmark -30.20% / -40.50% DD.
The matched-cost comparison supports SOL adaptive as the leading adaptive research candidate and BTC fixed
benchmark as the leading fixed candidate. It does not resolve incomplete funding coverage or the short,
overlapping 2026 validation horizon.

Data caveats remain material: SOL, BNB and XRP have no funding files; BTC funding coverage is incomplete.
Funding costs are therefore not fully represented. The 2026 rolling folds overlap in their training data
and cover only one year. Do not deploy based on these results; complete matched-cost rerun, strict funding
coverage, unseen-period validation and paper trading first.


## Matched-cost breakout optimization results (2026-12-02)

Commit `429cb7e` adds all 28 fixed-benchmark stress fold results to the optimizer outputs. The result
files now contain 140 test rows (four assets × seven folds × five variants). The stress assumptions
are identical for selected and fixed configurations: 5bp fee and 5bp slippage per side, in addition
to the base configuration's cost assumptions.

Research ranking:
1. SOL adaptive: +48.71% base / -11.62% stitched DD; +43.49% stressed / -12.13% DD; positive in 5/7 folds.
2. BTC fixed benchmark: +46.76% base / -13.08% DD; +40.59% stressed / -14.17% DD; positive in 4/7 folds.
3. BNB fixed benchmark has higher base and stressed returns than BNB adaptive, while adaptive has lower drawdown.
4. XRP remains negative in both variants and is excluded from candidate portfolio recommendations.

Do not select SOL solely from the headline compound return: its seven 30-day test folds cover one year,
training windows overlap, there are only 60 selected trades, and no SOL funding cache exists. BTC
funding coverage is incomplete. The stress case is a fixed cost bump, not a calibrated spread/impact
model. No live or demo readiness follows from this study.

## Next validation gate: untouched forward SOL holdout

Freeze the SOL candidate without further parameter changes at lookback 120, exit lookback 72,
higher-timeframe EMA 50/200, volume filter disabled, and the existing 4 ATR / 35% giveback exit.
This is the modal configuration among SOL's eligible training-fold picks. Keep the BTC fixed
benchmark as a separate comparator; do not blend or retune them using the forward period.

The cached candles currently end at 2026-11-26. As of 2026-12-02, the new untouched period is too
short for a meaningful 30-day test. After at least 30 complete days have accrued, fetch SOL 15m and
1H candles for the holdout plus at least 60 days of warm-up using `okx_fetch.py`, then evaluate
the frozen configuration on that period only. Fetch the available recent SOL funding history
separately with `tools/okx_risk_data.py --kind funding`; explicitly disclose any part of the
holdout that cannot be covered because the public history window is limited. Do not synthesize
missing funding. Require gap-free candle data and exact warm-up/test boundaries.

Acceptance criteria: positive net return after base costs and the matched 5bp+5bp stress,
drawdown within the predeclared risk limit, no reliance on a single oversized trade, and
trade-level review of fees/funding. Report the full period and monthly/weekly breakdown, but
do not optimize settings on the holdout. If the holdout fails, keep the result and investigate
the failure; do not roll the test window forward until it becomes profitable.


## Clean strategy baseline reset (2026-12)

Research policy is reset to ticker-universal hypotheses with fixed rules and minimal optimization. Existing result artifacts are retained as historical evidence, but they are not the new baseline and must not be mixed with the next run.

Added `tools/fresh_baseline.py` to evaluate every YAML under `strategies/` with the current engine across BTC, ETH, SOL, BNB and XRP datasets. It uses one fixed interval (2026-03-02 inclusive to 2026-11-27 exclusive), 60 calendar days of unscored warm-up, unchanged signal parameters, $10,000 starting equity, 100% allocation, 1x leverage, no funding-time forced flat, cached funding when available with zero fallback, and identical costs: 5 bp fee + 2 bp slippage per side for base and 5 bp + 5 bp per side for stress. Margin proxies are disabled. Funding coverage is recorded; missing funding is never synthesized. Missing or invalid asset/strategy runs remain explicit failure rows.

The runner writes a new timestamped CSV and does not overwrite old results. The initial baseline is pending local execution and review; no fresh backtest result is claimed in this commit. No CI was triggered.

Added `STRATEGY_REGISTRY.md` with provisional historical classifications so weak or redundant hypotheses are not recreated under cosmetic parameter changes. Those labels are historical priors only; the clean baseline will confirm or revise them without deleting the old evidence.


## Clean cross-asset strategy baseline results (2026-12-02)

The owner ran `python tools/fresh_baseline.py` locally and pushed
`results/fresh_baseline_20261202T081647Z.csv`. The artifact contains 125 successful rows:
25 strategy YAML configurations × BTC, ETH, SOL, BNB and XRP. All rows completed; no strategy/asset
failure rows were emitted. Test period is 2026-03-02 inclusive to 2026-11-27 exclusive, with
60 calendar days of unscored indicator warm-up. No signal parameters were optimized or changed.

### Screening outcomes

- Momentum fast/slow/conservative/altbias: every variant was negative at base costs on all five
  instruments. The entire family is marked `REJECTED_SCREEN`.
- Bollinger + RSI mean reversion fast/slow/conservative/altbias: every variant was negative at
  base costs on all five instruments. The family is marked `REJECTED_SCREEN`.
- EMA fast/altbias and Donchian fast/altbias: no base-cost positive instrument across the five;
  marked `REJECTED_SCREEN`.
- EMA slow/conservative/low-turnover and Donchian slow/conservative: mixed results, without broad
  cross-asset confirmation; marked `MIXED_NOT_UNIVERSAL`.
- Slow Donchian + giveback is the strongest result set: BTC +33.6%, ETH +13.3%, SOL +11.5%,
  BNB +7.3%, XRP -38.9% base net returns. Under stress (5bp fee + 5bp slippage per side),
  the first four remain positive but XRP is -42.4%. XRP max drawdown is -44.3%.
  This is explicitly **not universal** and is not promoted as a ticker-specific strategy.
- Other giveback variants are mixed or weak and do not earn promotion.

No strategy currently qualifies as `RETAIN_FOR_FURTHER_VALIDATION` under the universal standard.
Do not remove XRP, create ticker-specific exceptions, or tune the strongest row to rescue it.

### Asset-level baseline

Across all 25 configurations, average base return was BTC -18.4%, ETH -31.4%, SOL -13.5%,
BNB -27.7%, XRP -36.3%. Positive base-cost rows: BTC 7/25, ETH 2/25, SOL 8/25, BNB 1/25,
XRP 0/25. Positive stress rows: BTC 6/25, ETH 1/25, SOL 4/25, BNB 1/25, XRP 0/25.

### Cost and data caveats

Base costs are 5bp fee + 2bp slippage per side. The stress case is **total** 5bp fee + 5bp
slippage per side (not an additional 5bp on top of both base components). Funding coverage is
incomplete: BTC 34.28%; ETH, SOL, BNB and XRP 0%. Missing funding is not evidence of zero
funding cost, so these are not fully funding-adjusted results and may be optimistic.

The interval is one historical 2026 sample, not an independent forward holdout. Starter/no-flat
twins can produce duplicate rows because the baseline runner disables funding-time forced-flat
behavior uniformly; they are not independent hypotheses. Preserve the CSV as immutable evidence.
No CI workflow was triggered and no test pass is claimed by this audit update.

### Research direction

Close the current EMA crossover, Donchian breakout, Bollinger/RSI mean-reversion, return/volume
momentum and giveback-overlay lines of exploration unless a future proposal is a materially
different market hypothesis. New candidates must be simple, ticker-universal, predeclared and
evaluated unchanged across the complete fixed universe. A failed result is recorded and retired;
do not optimize, add per-ticker filters, or cherry-pick instruments or dates.


## Frozen trend-pullback hypothesis registered (2026-12-02)

Added `trend_pullback_v1` as a new signal family and one fixed YAML configuration. This is a
pullback-reclaim entry, not a fast/slow EMA state crossover and not a Donchian new-high/new-low
breakout:

- 15m EMA(20/50) defines local trend.
- 1H EMA(50/200) provides the common directional regime gate.
- Long entry: previous 15m close at/below EMA20, current close above EMA20, and EMA20 > EMA50.
  Short entry is the exact mirror.
- Exit when close crosses EMA50 against the position or the 1H regime gate turns off.
- Signal decisions fill at the next 15m open. No volume/volatility filter, ATR/profit-lock/time
  exit, funding-time avoidance, scaling, or ticker-specific condition.

The signal family is implemented in `signals.py`; the frozen configuration is
`strategies/trend_pullback_v1.yaml`; the predeclared hypothesis and evaluation contract are in
`docs/strategy_research/trend_pullback_v1.md`. Regression tests were added to
`tests/test_engine.py` for hand-traced reclaim/exit behavior, higher-timeframe gate invalidation,
and config validation.

The prior 125-row baseline predates this new YAML and does not score it. Run locally:

```bash
python -m pytest -q tests/test_engine.py
python tools/fresh_baseline.py
```

The refreshed baseline should contain 130 rows (26 configs × five instruments) if every run
completes. Preserve the 125-row artifact. No tests were executed in this repository-editing
session and no CI workflow was triggered. Do not tune the new strategy after seeing the five
asset results; classify it as rejected, mixed or retained using the same predeclared screen.


## Trend pullback v1 baseline outcome (2026-12-02)

The user ran and pushed `results/fresh_baseline_20261202T090242Z.csv`. It contains 130 rows across 26 strategy configurations and BTC, ETH, SOL, BNB and XRP; all 130 rows report `status=ok`, with no failed rows.

`trend_pullback_v1` was negative on every instrument at base costs and under the 5bp fee + 5bp slippage stress case:

| Instrument | Base net return | Base max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -43.10% | -49.44% | 442 | 0.60 | -56.37% |
| ETH | -42.02% | -54.85% | 447 | 0.70 | -55.67% |
| SOL | -15.71% | -29.16% | 439 | 0.91 | -35.25% |
| BNB | -37.05% | -50.36% | 446 | 0.65 | -51.84% |
| XRP | -35.99% | -39.03% | 486 | 0.78 | -52.22% |

**Decision: REJECTED_SCREEN.** This is a clean failure under the predeclared ticker-universal screen. Do not optimize it or recreate it with minor EMA changes, extra filters, per-ticker exclusions or cherry-picked dates. Future work should test a materially different hypothesis.

Limitations remain unchanged: one historical interval, incomplete funding data (BTC 34.28%; all other assets 0%), so results are not fully funding-adjusted. All 130 backtest rows completed successfully, but this audit did not execute pytest or trigger CI. Both baseline artifacts remain immutable.

## Next pre-registered hypothesis: failed range-break reversal v1 (2026-12-02)

Added `range_sweep_reversal_v1` as a new OHLC-only hypothesis. It looks for a wick beyond the prior 96-bar range followed by a close back inside the range, in the half nearest the swept boundary. The position fades the failed extension; its stop is the signal candle extreme and its target is the frozen prior-range midpoint. Signals are decided at close and filled at the next bar open. Ambiguous candles that sweep both sides are ignored.

The implementation is in `signals.py`, the frozen configuration is `strategies/range_sweep_reversal_v1.yaml`, the hypothesis contract is `docs/strategy_research/range_sweep_reversal_v1.md`, and regression tests are in `tests/test_engine.py`.

This is not an order-book strategy: "range sweep" is only an OHLC price-action description. It does not infer actual liquidity, stop placement or hidden orders. The hypothesis uses no higher-timeframe gate, volume filter, oscillator, per-ticker override or parameter sweep.

After local tests pass, run the unchanged baseline command. With 27 strategy YAMLs, the next run should contain 135 rows (27 × five assets) if all runs complete. Preserve the existing 125-row and 130-row artifacts. Do not tune the new rules after seeing results. No CI was triggered by these repository changes; pytest has not been run in this environment.


## Failed range-break reversal v1 baseline outcome (2026-12-02)

The owner ran the refreshed baseline locally and pushed commit `b668eab` (135 rows = 27 YAML configurations × five instruments). Every row reports `status=ok`; no strategy/asset run failed. The fixed interval, 60-day warm-up, unchanged rules and common cost assumptions match the registered clean-baseline protocol.

`range_sweep_reversal_v1` failed on every instrument:

| Instrument | Base net | Max DD | Trades | Profit factor | Stress net |
|---|---:|---:|---:|---:|---:|
| BTC | -53.32% | -57.71% | 494 | 0.74 | -65.31% |
| ETH | -23.43% | -39.13% | 416 | 0.91 | -40.36% |
| SOL | -72.35% | -74.06% | 502 | 0.68 | -79.56% |
| BNB | -60.04% | -61.06% | 527 | 0.66 | -70.90% |
| XRP | -72.91% | -75.19% | 566 | 0.68 | -80.73% |

**Registry decision: `REJECTED_SCREEN`.** The mean base return is -56.4%, mean stress return -67.4%, and mean drawdown -61.4%. This failed-auction / prior-range wick-sweep fade is retired. Do not retune its lookback, close location, stop or target, and do not exclude assets to make it pass. The next strategy must be a materially different hypothesis.

Across the full inventory, `breakout_slow_giveback_v3` has the highest mean base return (+5.4%) and is positive on four assets, but loses 38.9% on XRP; its mean stressed return is -0.6%. It remains mixed and is not universal. No strategy is promoted to `RETAIN_FOR_FURTHER_VALIDATION`.

Funding coverage remains BTC 34.28%, ETH/SOL/BNB/XRP 0%. Results are therefore not fully funding-adjusted. The artifact is retained unchanged. This review inspected committed results only; no pytest execution or CI workflow is claimed.


## Volume-climax exhaustion v1 implementation (2026-12-02)

The next hypothesis is registered and implemented as `volume_climax_exhaustion_v1`:

- Signal implementation: `signals.py` (`volume_climax_exhaustion` family).
- Frozen config: `strategies/volume_climax_exhaustion_v1.yaml`.
- Predeclared contract: `docs/strategy_research/volume_climax_exhaustion_v1.md`.
- Regression coverage: `tests/test_engine.py` for long/short mirrored confirmation, close-based stop/2R exit behavior, missing-volume failure and parameter validation.

Frozen parameters: 96-bar prior-volume mean, relative volume >= 3.0, ATR(96), true range >= 2.0 ATR, close in outer 20% of the climax candle, one immediately following opposite-colour confirmation candle, and 2R target measured from confirmation close. Stop and target are frozen at confirmation. No HTF gate, extra filters, delayed confirmation, ticker overrides or optimization.

The new YAML adds five expected rows to the complete baseline (28 configurations × five assets = 140 rows). This is only a forecast; no test or backtest has yet been executed in this repository-editing session. Run locally:

```bash
python -m pytest -q tests/test_engine.py
python tools/fresh_baseline.py
```

Preserve all earlier CSV artifacts. If tests fail, fix the implementation before running the baseline. If volume is absent for an instrument, retain the explicit failure row rather than substituting a different volume field or excluding the instrument. No CI workflow was triggered.


## Volume-climax exhaustion v1 baseline outcome (2026-12-02)

The owner ran the unchanged fresh baseline locally and pushed `results/fresh_baseline_20261202T094852Z.csv`. It contains 140 rows (28 strategy YAML configurations × BTC, ETH, SOL, BNB and XRP); every row reports `status=ok`. The volume-climax strategy was evaluated on the same fixed interval (2026-03-02 inclusive to 2026-11-27 exclusive), with 60 calendar days of unscored warm-up and unchanged signal parameters.

| Instrument | Base net | Max DD | Trades | Profit factor | Stress net |
|---|---:|---:|---:|---:|---:|
| BTC | +8.57% | -10.32% | 68 | 1.25 | +4.23% |
| ETH | -3.69% | -14.38% | 49 | 0.89 | -6.47% |
| SOL | +8.48% | -12.35% | 37 | 1.27 | +6.10% |
| BNB | +6.11% | -14.16% | 53 | 1.22 | +2.79% |
| XRP | -15.09% | -19.84% | 38 | 0.56 | -17.02% |

**Decision: `MIXED_NOT_UNIVERSAL`.** Three of five instruments are positive at base costs and remain positive under stress; ETH and XRP are negative in both cases. Mean base return is +0.88%, while mean stressed return is -2.07%. This is not a universal strategy and does not qualify for `RETAIN_FOR_FURTHER_VALIDATION`. Do not remove XRP/ETH or tune the fixed rule to rescue them. Trade counts are modest (37–68 per asset), so estimates are also relatively sparse.

Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%). The reported returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the CSV unchanged. This audit update reviewed committed artifacts only; it did not execute pytest or trigger CI.


## Indicator research expansion (2026-12-02)

Added `docs/strategy_research/indicator_research_catalog.md` to broaden the research queue beyond the price-action and indicator families already screened. It distinguishes genuinely new market-behaviour hypotheses from cosmetic substitutions (for example, Stochastic/Williams %R oversold rules for rejected RSI mean reversion, or Keltner bands used as a renamed Donchian breakout).

The initial priority order is:
1. Choppiness-to-volatility-expansion regime transition.
2. ADX/DMI directional-strength transition.
3. Chaikin Money Flow pressure persistence.
4. VWAP acceptance/rejection, contingent on explicit session and volume-data definitions.

The catalog is an exploratory map, not a set of implemented or baseline-pending strategies. No indicator was added to the engine and no tests/backtests were run for this documentation-only change. No CI was triggered.


## Choppiness-to-volatility expansion v1 registered (2026-12-02)

Registered and implemented the first indicator-led hypothesis from the expanded research catalog. The frozen contract is in `docs/strategy_research/choppiness_volatility_expansion_v1.md`; the strategy is `strategies/choppiness_volatility_expansion_v1.yaml`; the signal family is `choppiness_volatility_expansion` in `signals.py`.

The rule is a 15m CHOP(96) down-cross through 61.8 while ATR(14) is above the preceding 96-bar mean ATR(14). The expansion candle body determines long/short direction. The position remains open while CHOP is below 61.8 and exits when CHOP returns to or above the threshold; the common engine applies a close-based 2×ATR(14) protective stop. No channel boundary, HTF alignment, volume filter, ticker override or parameter sweep is used.

Deterministic tests cover the CHOP formula, long/short state transitions, exit on return to choppy conditions, rejection of non-directional/non-expansion entries, and threshold validation. The new YAML raises the expected clean-baseline size to 145 rows (29 configurations × five assets), assuming all runs complete. This is a forecast only: tests and backtests have not been run in this repository-editing session. Run locally with `python -m pytest -q tests/test_engine.py` followed by `python tools/fresh_baseline.py`. Preserve all prior CSVs. No CI was triggered.


## Choppiness-to-volatility expansion v1 baseline outcome (2026-12-02)

The owner ran the unchanged 29-configuration baseline locally and pushed `results/fresh_baseline_20261202T171146Z.csv`. It contains 145 rows (29 strategy YAML configurations × BTC, ETH, SOL, BNB and XRP), and all rows report `status=ok`. The interval, 60-day unscored warm-up, execution assumptions and base/stress costs match the frozen baseline protocol.

| Instrument | Base net | Max DD | Trades | Profit factor | Stress net |
|---|---:|---:|---:|---:|---:|
| BTC | -0.73% | -6.16% | 5 | 0.82 | -1.03% |
| ETH | -12.70% | -12.70% | 10 | 0.01 | -13.23% |
| SOL | -10.83% | -20.16% | 12 | 0.26 | -11.47% |
| BNB | -4.43% | -6.40% | 5 | undefined | -4.72% |
| XRP | -0.005% | -18.38% | 25 | 1.00 | -1.49% |

**Decision: `REJECTED_SCREEN`.** All five instruments are non-positive at base costs and negative under stress. Mean base return is -5.74%; mean stressed return is -6.39%; mean max drawdown is -12.76%. XRP is nearly flat before costs but remains slightly negative. Trade counts are sparse (5–25), so the screen has limited statistical power; this is a reason for caution in interpretation, not permission to optimize or rerun cosmetic variants.

The exact CHOP(96) 61.8 regime down-cross with ATR(14) expansion, candle-body direction and CHOP regime exit is retired. Do not tune thresholds, periods, stop distance, direction or add filters to rescue it. The next candidate must be a materially different indicator hypothesis.

Funding coverage remains BTC 34.28% and 0% for ETH/SOL/BNB/XRP. These returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. The 145-row artifact is preserved unchanged. This review inspected committed results only; no pytest execution or CI workflow is claimed.



## ADX/DMI directional-strength transition v1 registered (2026-12-03)

Added the second candidate from the indicator research queue. The frozen contract is docs/strategy_research/adx_dmi_directional_transition_v1.md; configuration is strategies/adx_dmi_directional_transition_v1.yaml; signal family is adx_dmi_transition in signals.py.

The rule uses Wilder DMI/ADX(14). It enters only when ADX crosses from below 20 to at/above 20 while rising; +DI/-DI leadership selects long/short direction. It exits when ADX falls below 20 or DI leadership ceases to support the open position. The common engine applies a close-based 2×ATR(14) protective stop. Higher-timeframe alignment is disabled. No EMA gate, channel breakout, CHOP/ATR gate, volume filter, parameter sweep or ticker-specific rule is included.

Added deterministic tests for DMI/ADX output, long/short transition state, DI-leadership exit, absence of entry without a fresh ADX threshold cross, and parameter validation. Expected full baseline size is 150 rows (30 YAMLs × five assets), assuming all runs complete. This is a forecast, not a result. The repository editing session did not execute pytest or run a backtest, and no CI was triggered. Owner should pull main, run the test suite locally, then run the fixed fresh baseline and push the new timestamped CSV. Preserve all prior artifacts.


## ADX/DMI directional-strength transition v1 — screened and retired (2026-12-03)

The owner ran the frozen 30-configuration baseline and pushed `results/fresh_baseline_20261202T212043Z.csv`. It contains **150 rows** (30 YAML configurations × BTC, ETH, SOL, BNB and XRP); all 150 rows report `status=ok`. The evaluation interval is 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 unscored calendar days of warm-up and the common execution/cost protocol.

| Instrument | Base net return | Max drawdown | Trades | Profit factor | Stress net return |
|---|---:|---:|---:|---:|---:|
| BTC | -40.59% | -47.96% | 418 | 0.68 | -53.78% |
| ETH | -29.00% | -40.99% | 433 | 0.82 | -45.25% |
| SOL | -59.69% | -60.38% | 463 | 0.63 | -69.49% |
| BNB | -49.01% | -50.21% | 490 | 0.65 | -62.02% |
| XRP | -53.46% | -55.61% | 452 | 0.63 | -64.53% |

**Decision: `REJECTED_SCREEN`.** No instrument was profitable at base costs or stress costs. Mean base return was -46.35%, mean stressed return -59.01%, and mean max drawdown -51.03%. The system generated 2,256 trades in total. The result is a broad failure, not an isolated asset or marginal cost sensitivity.

Retire this exact ADX(14) crossing above 20 with rising-strength / DI-leadership entry, ADX-or-DI exit and 2×ATR stop. Do not tune the period, threshold, DI direction, exits or stop; do not add gates or exclude assets. Any future ADX-related proposal must express a materially different market hypothesis, not a cosmetic variant.

Funding coverage remains incomplete: BTC 34.28%; ETH, SOL, BNB and XRP 0%. Returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the 150-row CSV unchanged. This review inspected committed results only; it did not execute pytest or trigger CI.


## CMF pressure persistence v1 registered (2026-12-03)

Added a distinct volume-weighted pressure hypothesis. Frozen contract: `docs/strategy_research/cmf_pressure_persistence_v1.md`; config: `strategies/cmf_pressure_persistence_v1.yaml`; signal family: `cmf_pressure_persistence` in `signals.py`.

CMF uses the 96-bar rolling sum of close-location multiplier × `vol_contracts`, divided by rolling volume. Zero-range candles contribute zero money-flow volume. Missing, non-finite or negative volume is an explicit data error. Enter after three consecutive CMF closes >= +0.10 (long) or <= -0.10 (short); exit at the +0.05 / -0.05 release band. Shared close-based 2×ATR(14) stop, next-bar-open execution, no HTF alignment. No other indicator gates, breakout, divergence, volume spike, ticker-specific rule or sweep.

Added deterministic regression tests for CMF arithmetic, long/short persistence and release exits, invalid/missing volume, and parameter validation. Expected full baseline size is 155 rows (31 YAML configurations × five assets), assuming all runs complete. This is a forecast, not a result. The repository editing session did not execute pytest or backtests and did not trigger CI. Owner should pull main, run tests locally, then run the standard fresh baseline and push the timestamped CSV. Preserve all previous artifacts.


## CMF pressure persistence v1 — screened (2026-12-03)

Reviewed the pushed artifact `results/fresh_baseline_20261202T214121Z.csv`: 155 rows (31 configurations × five instruments), all `status=ok`, evaluated 2026-03-02 inclusive to 2026-11-27 exclusive with 60 unscored calendar days of warm-up.

| Instrument | Base return | Stress return | Max drawdown | Trades | Profit factor |
|---|---:|---:|---:|---:|---:|
| BTC | +7.98% | +0.72% | -13.25% | 116 | 1.126 |
| ETH | -16.00% | -20.34% | -24.80% | 88 | 0.755 |
| SOL | -1.88% | -7.16% | -21.10% | 92 | 0.972 |
| BNB | -1.87% | -9.23% | -27.42% | 130 | 0.970 |
| XRP | +0.58% | -5.45% | -23.19% | 103 | 1.009 |

Mean base return -2.24%; mean stress return -8.29%; mean max drawdown -21.95%; 529 total trades. Only BTC remains positive under the common cost stress; ETH is materially negative, and SOL/BNB are negative at both cost levels. **Decision: `MIXED_NOT_UNIVERSAL`.** Retire this exact CMF(96), three-bar ±0.10 pressure persistence / ±0.05 release-band hypothesis. No threshold, period, persistence, exit or stop tuning; no added gates or asset exclusions.

Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%), so returns are not fully funding-adjusted and may be optimistic. This is one historical interval, not independent forward validation. Preserve the CSV unchanged. This review inspected committed artifacts only; it did not execute pytest or trigger CI.


## UTC-day anchored VWAP acceptance v1 implemented (2026-12-03)

The owner confirmed that the local VWAP cache audit passed for BTC, ETH, SOL, BNB and XRP: zero duplicate timestamps, misaligned timestamps, gaps and zero-volume bars; UTC timestamps and base/quote volume fields were valid.

Added the frozen contract `docs/strategy_research/vwap_daily_acceptance_v1.md`, signal family `vwap_daily_acceptance` in `signals.py`, and config `strategies/vwap_daily_acceptance_v1.yaml`. VWAP uses daily cumulative OKX quote turnover divided by base quantity, resetting at 00:00 UTC. Entry requires a close crossing VWAP followed by a second completed close holding on the new side, all within the same UTC day. Exit is a close back through VWAP or a forced flatten at the UTC-day boundary; the shared engine applies the 2×ATR(14) close-based stop. Both volume columns are mandatory, finite and non-negative; zero-volume pairs must be consistent. The 00:00 UTC anchor is a research convention, not an exchange-defined session.

Added deterministic tests for daily volume-weighted arithmetic and reset, invalid/missing volume, acceptance/reclaim, cross-day suppression, UTC-day flattening and ATR warm-up. Status is **IMPLEMENTED — AWAITING LOCAL TESTS**. Expected baseline size is 160 rows (32 configurations × five assets), assuming all runs complete. This editing session did not execute pytest or a backtest and did not trigger CI. Owner should pull main and run the targeted tests, then the full test suite; only after tests pass should the fixed fresh baseline be run. Preserve previous artifacts and do not tune the hypothesis.


## UTC-day anchored VWAP acceptance v1 — screened and rejected (2026-12-03)

Reviewed the latest pushed 160-row fresh-baseline artifact (32 strategy configurations × five instruments); all rows report `status=ok`. The common interval was 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 unscored calendar days of warm-up.

| Instrument | Base return | Stress return | Max drawdown | Trades | Profit factor |
|---|---:|---:|---:|---:|---:|
| BTC | -93.70% | -97.96% | -93.95% | 1,874 | 0.522 |
| ETH | -93.19% | -97.90% | -93.25% | 1,955 | 0.614 |
| SOL | -96.62% | -98.93% | -96.95% | 1,909 | 0.511 |
| BNB | -92.69% | -97.48% | -92.98% | 1,775 | 0.473 |
| XRP | -95.18% | -98.47% | -95.59% | 1,905 | 0.502 |

Mean base return -94.28%; mean stress return -98.15%; mean max drawdown -94.54%; 9,418 trades total. All five instruments were deeply negative at both cost levels and all profit factors were below 1. **Decision: `REJECTED_SCREEN`.** Retire this exact UTC-day VWAP cross-and-hold hypothesis. No anchor, hold-length, entry, exit, stop or filter tuning; no ticker-specific rescue or cosmetic VWAP variants.

Funding coverage remains incomplete (BTC 34.28%; ETH/SOL/BNB/XRP 0%). The losses are sufficiently severe that missing funding data does not change the screen decision. This is one historical interval, not independent forward validation. Preserve the baseline CSV unchanged. The pushed commit contains the baseline CSV, not a pytest log; this review did not execute pytest or trigger CI and does not independently verify the local test run.


## Normalized Ease of Movement continuation v1 implemented (2026-12-03)

Selected a distinct EOM hypothesis after retiring the VWAP acceptance screen. Frozen contract: `docs/strategy_research/normalized_eom_continuation_v1.md`. The formula uses normalized midpoint displacement × normalized candle range divided by relative OKX quote turnover; both the turnover reference and trigger magnitude use prior-only 96-bar medians. Entry occurs on a directional EOM threshold cross; exit occurs when EOM returns through zero. The shared engine applies the close-based 2×ATR(14) stop.

Implemented `normalized_eom_continuation` in `signals.py`, added `strategies/normalized_eom_continuation_v1.yaml`, and added deterministic tests in `tests/test_engine.py` for arithmetic/warm-up, invalid market data, entry and zero-cross exit. The rule uses `vol_quote` only and fails closed on missing, non-finite or non-positive quote turnover. No alternate normalization, CMF/VWAP/ADX/CHOP/EMA filters, parameter sweeps or ticker-specific overrides are included.

Status is **IMPLEMENTED — AWAITING LOCAL TESTS**. Expected baseline size is 165 rows (33 strategy YAMLs × five instruments), assuming all runs complete. This is a forecast only: this editing session did not execute pytest or a backtest and did not trigger CI. Owner should pull main, run the targeted EOM tests and full test suite, then run the unchanged fresh baseline only if tests pass. Preserve all earlier artifacts.


## Normalized Ease of Movement continuation v1 baseline — rejected (2026-12-03)

Reviewed artifact `results/fresh_baseline_20261203T013621Z.csv`: 165 rows (33 strategy configurations × five assets), all status=ok. The EOM strategy results were:

| Instrument | Base return | Max DD | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -99.9975% | -99.9976% | 7,345 | 0.352 | -100.0000% |
| ETH | -99.9977% | -99.9978% | 7,545 | 0.448 | -100.0000% |
| SOL | -99.9966% | -99.9969% | 7,433 | 0.471 | -100.0000% |
| BNB | -99.9984% | -99.9984% | 7,475 | 0.273 | -100.0000% |
| XRP | -99.9976% | -99.9977% | 7,469 | 0.389 | -100.0000% |

Aggregate: mean base return **-99.9976%**, mean max drawdown **-99.9977%**, mean stress return **-100.0000%**, **37,267 trades** total (7,453 average per asset), mean profit factor **0.387**. All 165 baseline rows completed with `status=ok`; 33 strategy configs × five assets. Evaluation interval: 2026-03-02 inclusive to 2026-11-27 exclusive; 60 calendar days warm-up.

Decision: **REJECTED_SCREEN**. The exact normalized EOM continuation hypothesis lost approximately 100% of equity on all five assets and produced 37,267 trades with mean profit factor 0.387. The high trade count is recorded as an observed outcome, not a tuning target. No trigger, normalization, exit, stop or turnover filter changes are authorized. The full baseline artifact is preserved unchanged. Funding coverage remains incomplete (BTC 34.28%, other assets 0%). The baseline commit did not include pytest output, so this audit does not claim the targeted or full test suite passed. No CI was triggered.


## Aroon directional persistence v1 baseline — mixed and not universal (2026-12-03)

Reviewed artifact: `results/fresh_baseline_20261203T023657Z.csv`. The full baseline contains 170 rows (34 strategy configurations × five instruments); all 170 rows completed with `status=ok`. Aroon results:

| Instrument | Base return | Max drawdown | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -22.81% | -38.42% | 207 | 0.792 | -31.84% |
| ETH | -11.86% | -29.82% | 206 | 0.925 | -22.10% |
| SOL | -33.45% | -38.85% | 201 | 0.748 | -41.03% |
| BNB | 23.31% | -20.85% | 209 | 1.177 | 8.79% |
| XRP | -40.55% | -45.25% | 204 | 0.685 | -47.41% |

Aggregate Aroon metrics: mean base return **-17.07%**, mean max drawdown **-34.64%**, mean stress return **-26.72%**, mean profit factor **0.865**, and **1027 trades** (about 205 per instrument). Only **1/5** instruments were positive at base costs and **1/5** at stress costs. BNB was the only positive instrument at both cost levels; BTC, ETH, SOL and XRP were negative at both.

Decision: **MIXED_NOT_UNIVERSAL**. This does not qualify for further validation under the common five-asset standard. Retire this exact 96-bar Aroon oscillator ±50 cross / zero-line exit hypothesis. Do not create a BNB-only strategy, change thresholds/lookback/exits/stops, add filters, exclude assets or create cosmetic variants. The BNB result is retained as historical evidence, not permission for ticker-specific rescue.

Funding coverage is incomplete: BTC 34.28% and ETH/SOL/BNB/XRP 0%. The result is therefore not fully funding-adjusted and is one historical interval, not independent forward validation. Preserve the CSV unchanged. The user reported that the local test suite passed (118 tests); this review did not independently execute tests or trigger CI.


## Bollinger compression breakout v1 implementation (2026-12-03)

Registered the next distinct indicator hypothesis after the Aroon screen: volatility contraction followed by a close-confirmed Bollinger-band escape. Frozen contract: `docs/strategy_research/bb_compression_breakout_v1.md`. The strategy uses 20-period SMA Bollinger Bands at 2 population standard deviations; compression is band width at/below the prior 96-bar 10th percentile; an eligible breakout must occur within 12 completed bars after a compression bar. Long/short entries are closes crossing outside the respective band, filled next bar open. Exit is a close back inside the outer band, with the shared close-based 2×ATR(14) protective stop.

Added signal family `bb_compression_breakout` in `signals.py`, configuration `strategies/bb_compression_breakout_v1.yaml`, and deterministic tests in `tests/test_engine.py`. No other indicators, volume filters, asset exclusions or parameter sweeps are included. Expected baseline size is 175 rows (35 YAML configurations × five assets), subject to successful runs. The owner reported that the four targeted `bb_compression_breakout` tests passed. The subsequent unchanged fresh baseline is reviewed below. Preserve prior results and do not tune the hypothesis.


## Bollinger compression breakout v1 baseline — rejected (2026-12-04)

Reviewed artifact: `results/fresh_baseline_20261203T213658Z.csv`. The full baseline contains 200 rows (40 strategy configurations × five instruments); all 200 completed with `status=ok`. Bollinger results:

| Instrument | Base return | Max drawdown | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -66.81% | -70.37% | 757 | 0.290 | -78.94% |
| ETH | -58.65% | -61.35% | 724 | 0.460 | -73.23% |
| SOL | -66.00% | -68.18% | 739 | 0.420 | -78.19% |
| BNB | -69.39% | -71.37% | 763 | 0.294 | -80.65% |
| XRP | -64.10% | -65.64% | 729 | 0.417 | -76.83% |

Mean base return was **-64.99%**, mean drawdown **-67.38%**, mean stress return **-77.57%**, mean profit factor **0.374**, and total trades **3,712**. Every asset was deeply negative at base and stress costs; all profit factors were below 0.5.

Decision: **REJECTED_SCREEN**. Retire the exact frozen Bollinger compression breakout hypothesis. No parameter/lookback/threshold/entry/exit/stop tuning, filters, asset exclusions or ticker-specific variants. Preserve the baseline unchanged. Funding coverage remains incomplete (BTC 34.28%, other assets 0%); this does not alter the rejection given the magnitude and consistency of losses. The owner reported four targeted Bollinger tests passed; no full-suite result was included with the baseline commit. This review did not execute pytest or trigger CI.

## Auction volume effort/result v2 ablations — five-asset diagnostic screen (2026-12-04)

The same baseline artifact includes the four frozen v2 ablations across BTC, ETH, SOL, BNB and XRP. Mean results:

| Variant | Mean base return | Mean stress return | Mean max DD | Mean PF | Trades |
|---|---:|---:|---:|---:|---:|
| v2 acceptance | -44.50% | -62.24% | -53.93% | 0.781 | 3,234 |
| v2 anti-churn | -37.95% | -56.69% | -47.35% | 0.817 | 3,008 |
| v2 combined | -24.57% | -41.70% | -39.60% | 0.860 | 2,156 |
| v2 throttle | -61.09% | -75.76% | -63.77% | 0.673 | 3,958 |

All five assets were negative for every v2 variant except XRP on the combined variant (+1.90% base); the combined variant's other four asset returns were negative and its mean stress return remained -41.70%. These are not successful universal strategies. The combined ablation is the least poor v2 diagnostic, not a candidate for ticker-specific tuning or deployment. Record this as evidence that the tested v2 controls reduced losses/trade count relative to v1 in some cases but did not establish a viable edge. Do not iterate these fixed ablations into a parameter search. Funding remains incomplete and there is no untouched forward validation.


## Auction effort-result acceptance v1 baseline — rejected (2026-12-04)

The full suite passed before the baseline: `370 passed`. The clean artifact `results/fresh_baseline_20261204T101754Z.csv` contains 175 successful rows and no failures. The auction strategy produced BTC -20.42%, ETH -0.12%, SOL -27.67%, BNB -16.62% and XRP -9.54% at base costs; mean base return was **-14.88%**, mean stress return **-23.95%**, mean max drawdown **-27.70%**, and total trades **940**. Decision: **REJECTED_SCREEN**. Retire the exact 96-bar/24-bin/70% profile, two-bar acceptance, 1.50× effort, 0.50-ATR result and 2×ATR stop contract from tuning. Future auction proposals must be materially different.
