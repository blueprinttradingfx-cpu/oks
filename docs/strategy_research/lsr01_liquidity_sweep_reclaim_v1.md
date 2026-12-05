# LSR-01 — Liquidity Sweep Reclaim Trend Continuation v1

## Status

**MIXED_NOT_UNIVERSAL — BASELINE SCREENED; EXACT HYPOTHESIS RETIRED (2026-12-05).**

This is a testable research hypothesis, not a claim of profitability or an approved live-trading system. The strategy is intentionally distinct from the rejected MTF structure-break v1: it requires a higher-timeframe trend, a one-hour structure retest, a fifteen-minute failed liquidity break/reclaim, and a five-minute break of the reclaim candle. It does not use MACD or RSI as directional gates and does not reuse the old 15m structure-break + 5m structure-break sequence.

## Market behaviour being tested

In an established directional market, a pullback can briefly trade through a recently confirmed local swing level, trigger stops/liquidations, then close back inside the prior structure. If price subsequently breaks the reclaim candle's opposite extreme with expanding participation, continuation may follow.

The test asks whether this complete sequence has positive expectancy after realistic costs across the same five perpetual swaps. No claim is made that a wick through a swing level identifies actual stop orders or liquidation flow; OHLCV candles are only a proxy for the observable price/volume sequence.

## Timeframes and data

- 4H: directional regime.
- 1H: pullback / retest qualification.
- 15m: liquidity sweep and reclaim.
- 5m: trigger and execution.
- Required instruments: BTC-USDT-SWAP, ETH-USDT-SWAP, SOL-USDT-SWAP, BNB-USDT-SWAP, XRP-USDT-SWAP.
- Required data: confirmed OHLCV candles on all four timeframes. Contract volume must be present and finite on 5m.
- Candle indexes are UTC candle-open timestamps. Decisions occur at candle close. A higher-timeframe candle is visible only at its close.
- Data-readiness gate: PASSED. The owner reported `python tools/audit_mtf_data.py` passed for all five instruments and all four timeframes (5m, 15m, 1H, 4H), with no gaps, timestamp misalignments, invalid OHLC rows or coverage-nesting issues. The audit output was supplied on 2026-12-05. A data failure is reported explicitly; no asset is silently omitted.

## Frozen calculations

- 4H EMA(50) and EMA(200), calculated from completed 4H closes using standard `ewm(span=N, adjust=False, min_periods=N)`.
- 1H ATR(14), Wilder smoothing.
- 1H and 15m confirmed pivots use strict 2-left / 2-right fractals. A pivot at candle i is available only after candle i+2 closes. Equal-price ties do not qualify.
- 15m ATR(14), Wilder smoothing.
- 5m ATR(14), Wilder smoothing.
- 5m relative volume = current completed candle `vol_contracts` divided by the arithmetic mean of the previous 20 completed 5m candles' `vol_contracts`; current candle excluded from its reference mean.

## Long rules

All conditions must hold in causal sequence:

### A. 4H directional regime

At the latest completed 4H close:
1. Close > EMA(50).
2. EMA(50) > EMA(200).
3. EMA(50) is greater than its value four completed 4H bars earlier.

The short regime is the exact mirror: close < EMA(50), EMA(50) < EMA(200), and EMA(50) lower than four 4H bars earlier. If neither regime is valid, no new setup is allowed.

### B. 1H pullback / structure retest

A bullish 1H retest event occurs on a completed 1H candle when:
1. The latest completed 4H regime is bullish.
2. The 1H candle's low reaches or crosses the latest already-confirmed 1H swing high (the prior resistance level).
3. The 1H candle closes strictly above that same swing-high level.
4. The 1H candle closes above its open.

The retested swing high must have been confirmed before the retest candle began. The event is valid for the next four completed 15m candles after the 1H candle closes. It expires after that window or immediately when the 4H bullish regime ceases to hold.

The bearish event is mirrored: 1H high reaches/crosses the latest already-confirmed 1H swing low, then closes below that level with a bearish candle, while the 4H regime is bearish.

### C. 15m liquidity sweep and reclaim

During a valid 1H event, a bullish 15m sweep/reclaim occurs when:
1. The completed 15m candle's low is strictly below the latest already-confirmed 15m swing low.
2. Its close is strictly above that same swing-low level.
3. It closes above its open.
4. The 4H regime remains bullish.

The pivot must have been confirmed before the 15m sweep candle began. The sweep candle's close is the reclaim confirmation time. A sweep cannot be reused if it occurred before the 1H retest event became valid.

The bearish event is mirrored: high strictly above the latest confirmed swing high, close strictly below that level, close below open, and bearish 4H regime.

### D. 5m entry trigger

A bullish 15m reclaim event is valid for the next three completed 5m decisions after its 15m candle closes. During that window, enter long on the first completed 5m candle that:
1. Closes strictly above the high of the 15m reclaim candle.
2. Has relative volume >= 1.20 using the previous 20 completed 5m bars as its reference.
3. Still has a valid bullish 4H regime.

Entry fills at the next 5m candle open. At most one entry may be taken from each 15m reclaim event. If no trigger occurs in the three-decision window, the event expires.

The short trigger is mirrored: 5m close strictly below the 15m reclaim candle low, relative volume >= 1.20, and valid bearish 4H regime.

## Position and execution contract

- Long and short are both allowed; one position maximum per instrument.
- No pyramiding, scaling, averaging down, martingale, same-candle reversal, or setup reuse.
- Initial stop for a long = 15m sweep low minus 0.25 × 5m ATR(14) measured on the 5m trigger candle close. For a short = 15m sweep high plus 0.25 × 5m ATR(14).
- The actual next-open entry fill must be on the valid side of the stop; otherwise discard the entry and consume the setup.
- Initial R is the absolute distance from actual entry fill to stop.
- Fixed target = 3R from actual entry fill.
- No trailing stop, break-even move, partial exit, time stop, discretionary exit, or giveback rule in v1.
- Stop and target are evaluated against each 5m candle OHLC after entry, including the entry candle. If both are touched in the same candle, stop is assumed first.
- A gap through the stop fills at the candle open with adverse slippage. A target is a resting limit and fills at target price, including a gap beyond target.
- Apply fees to entry and exit notional. Document exact fill accounting and test stop/target gaps, simultaneous touches, and next-open timing.
- No new setup formed while a position is open may trigger after that position exits. A fresh 1H retest and subsequent 15m sweep/reclaim are required after exit.

## Baseline and risk assumptions

Use the repository's fixed evaluation protocol:
- Evaluation: 2026-03-02 inclusive to 2026-11-27 exclusive.
- Warm-up: 60 calendar days, with indicator/pivot readiness checked independently.
- Initial equity: $10,000; equity fraction 100%; leverage 1x; margin model none.
- Base cost: 5bp fee + 2bp slippage per side.
- Stress cost: 5bp fee + 5bp slippage per side.
- Funding: cached when available; do not impute missing funding as actual zero. Report funding cashflows and coverage.
- Same rules and parameters on all five instruments.

The implementation must use the shared portfolio simulator or a clearly reconciled extension of it. A one-unit signal ledger alone is not a substitute for portfolio returns, funding, compounding, or drawdown. If the shared simulator cannot represent the frozen intrabar stop/target contract, extend it with deterministic tests rather than silently substituting close-only exits.

## Rejection and anti-overfitting rules

Reject the frozen hypothesis if it is broadly negative, fails under stress costs, has unacceptable drawdown, or depends on one instrument. Do not optimize thresholds, change pivot definitions, add indicators, vary holding periods, exclude assets, or create ticker-specific rules after inspecting results. Preserve all artifacts unchanged.

A positive historical screen is not approval for live trading. Funding completeness, an untouched later forward interval, and paper validation are separate gates.

## Implementation gate

1. **Passed:** all five assets passed the 5m/15m/1H/4H cache audit on 2026-12-05.
2. **Implemented:** causal close-time mapping for 4H regime, 1H retest, 15m sweep/reclaim and 5m trigger.
3. **Implemented:** strict 2L/2R pivot confirmation, event expiry, prior-20-bar relative volume, one-trigger-per-reclaim and post-exit fresh 1H retest requirement.
4. **Implemented:** dedicated 1x portfolio simulator with next-open fills, fixed 3R target, intrabar stop-first handling, adverse stop-gap slippage, target-limit gap fills, entry/exit fees, cached funding cashflows, marked equity, drawdown inputs and zero-equity floor.
5. **Passed (owner-reported):** focused LSR-01 tests: 17 passed; complete local suite: 460 passed. The repository reviewer did not execute tests and did not trigger CI.
6. **Completed:** the owner ran `python tools/run_lsr01_baseline.py` across all five assets. The summary and per-asset trade/equity/provenance artifacts are preserved in `results/lsr01_*_20261205T013540Z.*`.
7. **Screen decision:** MIXED_NOT_UNIVERSAL. Base returns: BTC -1.79%, ETH -1.67%, SOL +5.02%, BNB +0.78%, XRP -4.52%. Stress returns: BTC -1.96%, ETH -1.78%, SOL +5.11%, BNB +0.69%, XRP -4.76%. Mean base return -0.43%; mean stress return -0.54%; mean max drawdown -3.16%; 14 trades total (12 stops, two 3R targets). Only 2/5 assets were positive. SOL's +5.02% is one trade and is not evidence of a repeatable edge. BTC funding coverage was 34.28%; the other four assets had 0%, and recorded funding cashflows were zero. This is not a fully funding-adjusted result.
8. **Retired:** do not tune this exact hypothesis, change the asset set, or create a SOL/BNB-only version. Any future candidate must express a materially different market hypothesis and receive a new frozen specification.


## Baseline screen — mixed and not universal (2026-12-05)

Reviewed artifact: `results/lsr01_baseline_20261205T013540Z.csv`. All five assets completed successfully on the frozen 2026-03-02 through 2026-11-27 evaluation window with 60 calendar days of warm-up. The owner reported 17 focused tests and 460 full-suite tests passed before running the baseline.

| Instrument | Base return | Max drawdown | Trades | Profit factor | Stress return |
|---|---:|---:|---:|---:|---:|
| BTC | -1.79% | -2.00% | 3 | undefined (no winners) | -1.96% |
| ETH | -1.67% | -1.67% | 2 | undefined (no winners) | -1.78% |
| SOL | +5.02% | -2.71% | 1 | undefined (single winner) | +5.11% |
| BNB | +0.78% | -2.71% | 4 | 1.477 | +0.69% |
| XRP | -4.52% | -6.70% | 4 | undefined (no winners) | -4.76% |

Mean base return was approximately -0.43%, mean stressed return approximately -0.54%, and mean max drawdown approximately -3.16%. Across the five trade ledgers there were 14 trades: 12 stopped trades and two 3R target exits. Only SOL and BNB were positive, and SOL's entire positive result came from one trade. This is too sparse to establish an edge and does not meet the five-asset universality standard.

**Decision: `MIXED_NOT_UNIVERSAL`; retire this exact hypothesis.** Do not tune the pivots, event windows, volume threshold, stop buffer, reward multiple, or asset scope; do not create SOL-only or SOL/BNB-only variants. Preserve the summary, per-asset trade/equity files and manifests unchanged.

Funding coverage was BTC 34.28% and 0% for ETH, SOL, BNB and XRP. Recorded funding cashflows were zero, so the screen is not fully funding-adjusted. Stress returns are marginally better than base on SOL and BNB because the frozen execution contract recalculates the 3R target from the actual slippage-adjusted entry fill; higher entry slippage can therefore move the target as well as worsen the fill. This is contract-consistent but means the stress case is not a simple fixed-target replay. The reviewer inspected committed artifacts only and did not execute tests or backtests or trigger CI.
