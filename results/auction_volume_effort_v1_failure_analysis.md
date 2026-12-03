# Auction volume effort v1 — high-volatility failure analysis

## Scope and method

This analysis uses the BTC-USDT-SWAP 15-minute run already saved in `results/auction_volume_effort_v1/quant_lab/`. High volatility is measured with a 96-bar (24-hour) rolling standard deviation of log returns; trades are assigned the volatility regime at entry. This is diagnostic, not a new optimized test.

## Main findings

- The strategy finished at 39.24% of starting equity: net return **-60.76%**, maximum drawdown **-68.23%**, with **1,085 trades** and **21.6% win rate**.
- The high-volatility quartile (Q4) produced **248 trades**, net PnL **-1,382 USDT**, win rate **25.8%**, profit factor **0.843**, and rapid-flip rate **51.2%**. The low-volatility quartile (Q1) produced **307 trades**, net PnL **-2,564 USDT**, win rate **14.7%**, profit factor **0.458**, and rapid-flip rate **46.3%**.
- Costs are a major amplifier: gross trade PnL before recorded fees/funding was **813 USDT**, while fees were **6,886 USDT** and net PnL was **-6,076 USDT**. Turnover was **1,377.2×**. The strategy is therefore not merely directionally wrong; its high-frequency signal churn makes execution costs decisive.
- The top-decile volatility trades numbered **186** and averaged **-1.65 USDT** per trade with a **28.0%** win rate. The lowest two deciles numbered **260** and averaged **-8.96 USDT** per trade with a **13.5%** win rate.

## Failure points during high volatility

### 1. The effort proxy mistakes volatility expansion for confirmation
The entry rule treats high relative volume plus a minimum ATR-normalized spread as evidence of confirmation. In a volatility shock, both volume and spread rise mechanically across many bars. That makes the same bar look like “high effort + high result” even when it is a noisy liquidation cascade or a temporary overshoot. The strategy therefore enters after expansion rather than proving acceptance after the expansion.

### 2. The rolling Value Area moves too slowly during regime breaks
The POC/VAH/VAL proxies use a 96-bar rolling window. A 24-hour profile anchored in the prior regime can remain stale while price reprices rapidly. This creates false VAH/VAL reclaims and acceptance signals: price crosses a level because the profile has not caught up, not because the market accepted the new auction area.

### 3. Absorption and exhaustion are not separable from trend continuation
The implementation labels a narrow high-volume bar as possible absorption and a narrow low-volume bar as exhaustion, then uses a single next-bar confirmation. During high volatility, narrow relative spread can be caused by temporary pauses inside a continuing move. The one-bar confirmation is too short to distinguish true absorption from a pause before continuation.

### 4. POC-cross exits force churn in a wide, oscillating market
The exit is a close back through the rolling POC proxy. High-volatility markets repeatedly cross a moving POC while directional moves remain unresolved. That causes quick exits and immediate opposite entries. In the high-volatility quartile, rapid flips (four bars or fewer) occurred at a rate of **51.2%**, which compounds fees and slippage.

### 5. Next-bar-open execution is especially punitive after shock candles
Signals are decided at the close and filled at the next open. After a high-volume expansion bar, the next open can gap or continue away from the signal price. The backtest charges fixed slippage but does not model spread widening or market impact, so the reported stress result is likely still optimistic in the most violent bars.

### 6. No volatility throttle or cooldown exists
The strategy remains active through the highest-volatility states and has no cap on entries per hour/day, no post-loss cooldown, and no rule to stand aside when ATR or realized volatility jumps abruptly. This allows repeated signals during the same unresolved auction and turns one shock into a cluster of losses.


## Where losses cluster

- **2026-03-01**: -436 USDT net across 9 entries; fees 84; rapid-flip rate 77.8%.
- **2026-02-10**: -427 USDT net across 5 entries; fees 51; rapid-flip rate 80.0%.
- **2026-01-09**: -406 USDT net across 7 entries; fees 70; rapid-flip rate 57.1%.
- **2026-02-20**: -387 USDT net across 10 entries; fees 86; rapid-flip rate 90.0%.
- **2026-03-08**: -383 USDT net across 9 entries; fees 83; rapid-flip rate 55.6%.
- **2026-01-23**: -369 USDT net across 6 entries; fees 55; rapid-flip rate 33.3%.
- **2026-02-18**: -368 USDT net across 6 entries; fees 55; rapid-flip rate 33.3%.
- **2026-02-11**: -340 USDT net across 5 entries; fees 51; rapid-flip rate 60.0%.

The detailed daily and monthly tables are saved alongside this report.

## Interpretation

The core failure is a timing and state-identification problem: the strategy uses volume and candle range as if they identify participant intent, but during volatility shocks those variables are dominated by urgency and liquidation. The rolling profile and one-bar confirmation then react late, while the POC exit reacts too frequently. The resulting behavior is high exposure, many reversals, low win rate, and cost-sensitive negative expectancy.

No parameter rescue is recommended from this diagnostic alone. Any future redesign should be treated as a new hypothesis and predeclare a volatility throttle, profile reset/shortening rule, multi-bar acceptance test, and anti-churn cooldown before re-testing.
