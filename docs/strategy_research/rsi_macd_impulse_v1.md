# RSI regime-break / MACD impulse v1

## Status

**IMPLEMENTED — AWAITING OWNER-REPORTED LOCAL TESTS AND BASELINE**

This is one frozen, ticker-universal hypothesis. It is not a variant matrix and has no parameter sweep. It deliberately does not use liquidity sweeps, pivots, CHoCH, 1H retest gating, EMA50 price reclaim, or the earlier MTF EMA/RSI/MACD consensus variants.

## Hypothesis

A directional momentum regime shift may be more useful when the RSI regime transition is the trigger and MACD histogram expansion independently confirms momentum. A completed 1H EMA(50)/EMA(200) trend state restricts direction. This differs from the previously rejected MTF family, where EMA50 price location and/or MACD crossover events were the entry trigger and several oscillators were combined into consensus states.

## Frozen configuration

- Higher timeframe: 1H.
- Entry/execution timeframe: 15m.
- Higher-timeframe regime: EMA(50) > EMA(200) permits longs; EMA(50) < EMA(200) permits shorts. Equality/undefined values are neutral. This is the shared engine's standard EMA trend gate; only completed 1H candles are visible to 15m decisions.
- Entry indicators: Wilder RSI(14), MACD(12,26,9), standard EMA definitions.
- Long trigger: RSI crosses from at/below 55 to strictly above 55 on a completed 15m candle, while MACD histogram is strictly positive and greater than its prior completed value.
- Short trigger: RSI crosses from at/above 45 to strictly below 45, while MACD histogram is strictly negative and less than its prior completed value.
- The RSI threshold cross is the sole entry event; MACD histogram sign and one-bar expansion are confirmation. No repeated entry while the RSI remains on the same side of its trigger threshold.
- Exit long on the first completed 15m candle where RSI is at/below 50 or MACD histogram is at/below zero. Exit short on RSI at/above 50 or histogram at/above zero.
- Protective stop: 2.5 × entry-timeframe ATR(14), based on the signal candle close. The shared engine evaluates this stop on candle closes and fills the resulting exit at the next bar open; it is not an intrabar stop.
- Signal close / next 15m open execution, one position maximum, no pyramiding, no forced flat before funding.
- Long and short rules are exact directional mirrors.
- No profit target, trailing stop, time exit, giveback, volume filter, ADX/CCI filter, additional timeframe or position scaling.

## Causality and execution

All RSI/MACD decisions use the current completed 15m candle and its prior completed candle. The shared engine aligns 1H EMA values by making a higher-timeframe candle available only after its close. Signal decisions fill at the next 15m open. ATR stop decisions follow the shared engine's close-based / next-open convention. There is no same-candle fill or look-ahead.

## Evaluation protocol

Use the existing `python tools/fresh_baseline.py` protocol unchanged:
- BTC, ETH, SOL, BNB and XRP.
- 2026-03-02 inclusive through 2026-11-27 exclusive.
- 60 calendar days of unscored warm-up.
- $10,000 initial equity, 100% allocation, 1x leverage, no margin model.
- Base costs: 5 bp fee + 2 bp slippage per side.
- Stress costs: 5 bp fee + 5 bp slippage per side.
- Cached funding where available; report coverage and do not interpret missing funding as zero economic cost.
- Preserve the resulting timestamped CSV unchanged.

The baseline runner processes every YAML in `strategies/`, so the new artifact will also include all other registered YAML configurations. Compare only the `rsi_macd_impulse_v1` rows when reviewing this hypothesis.

## Decision rule and anti-overfitting

Classify the exact hypothesis from all five assets and both base/stress results. Do not optimize thresholds, periods, stop distance, timeframe pair, or asset selection after seeing results. A mixed or negative result is accepted and retired. Any later research must be a materially different hypothesis and documented before testing. One historical interval is only a screen; a promising result still needs complete funding data, an untouched forward interval and paper validation.

## Local verification

Run targeted tests, then the full suite locally. Do not trigger GitHub Actions/CI. Only after tests pass, run `python tools/fresh_baseline.py`, inspect the five strategy rows, and commit the generated results artifact to main. This repository change does not claim that tests or a baseline have already run.
