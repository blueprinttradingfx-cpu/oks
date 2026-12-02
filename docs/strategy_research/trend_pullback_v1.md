# Strategy hypothesis: trend pullback continuation v1

## Research intent

Test a market-behaviour hypothesis that is distinct from EMA crossover, Donchian breakout, Bollinger/RSI mean reversion and return-threshold momentum:

> In an established trend, a pullback through a short-term mean followed by a reclaim may offer a lower-turnover continuation entry than chasing a fresh high/low.

This is a hypothesis, not a claim of edge. The strategy is universal: one rule set, one parameter set, all instruments. No ticker-specific filters, parameter overrides, or activity-based exclusions.

## Frozen rules (no optimization)

Execution timeframe: 15m. Regime timeframe: 1H.

Long:
1. 1H EMA(50) is above EMA(200).
2. 15m EMA(20) is above EMA(50).
3. Previous 15m close was at or below EMA(20), and the current 15m close crosses back above EMA(20).
4. Enter at the next 15m bar open.

Short: exact mirror of the long conditions.

Exit:
- Long exits when the 15m close is below EMA(50), or the 1H bullish regime gate turns off.
- Short exits when the 15m close is above EMA(50), or the 1H bearish regime gate turns off.
- Exit signal fills at the next 15m open.
- No same-direction re-entry until a fresh reclaim cross occurs.

No volume filter, volatility filter, funding-time avoidance, profit lock, ATR stop, time stop, scaling, pyramiding, or ticker-specific condition is included in v1. Existing execution risk controls and realistic costs still apply.

## Fixed evaluation protocol

- Apply the exact same YAML parameters to every instrument.
- Initial cross-asset universe: BTC-USDT-SWAP, ETH-USDT-SWAP when a complete compatible cache exists, SOL-USDT-SWAP, BNB-USDT-SWAP, XRP-USDT-SWAP. Do not replace a missing/losing instrument with a hand-picked alternative.
- Use the same fixed screen interval as the clean baseline: 2026-03-02 inclusive to 2026-11-27 exclusive, with 60 calendar days of unscored warm-up. Run BTC, ETH, SOL, BNB and XRP. If data validation fails for an instrument, retain an explicit failure row; never exclude it because of performance.
- Report every instrument separately. Do not optimize portfolio weights or choose an asset subset.
- Base costs are 5 bp fee + 2 bp slippage per side. The predeclared stress case is total 5 bp fee + 5 bp slippage per side.
- Report net return, marked-to-market maximum drawdown, Sharpe/Sortino, trade count, exposure, profit factor, monthly returns, and per-instrument contribution.
- Funding must be reported with its actual coverage. Missing funding is not fabricated or silently treated as complete. The first baseline currently has BTC coverage of 34.28% and zero coverage for ETH, SOL, BNB and XRP; the result must be labelled incomplete until funding is improved.
- Preserve losing instruments and periods in the result set.

## Decision rule

This first run is a screening experiment, not proof of an edge. Reject the hypothesis if it is broadly negative after base costs, collapses under the cost stress, or only works because of one instrument or a small number of outsized trades. Do not tune parameters after seeing the results. If rejected, record the result and move to a genuinely different hypothesis.

A candidate that survives this screen still needs a later untouched forward period and paper-trading validation before any deployment discussion.

## Anti-overfitting contract

- No parameter sweep, genetic search, Bayesian optimization, or per-ticker calibration.
- No changing the universe, dates, filters, or rules after seeing performance.
- No repeated reruns with small parameter edits.
- Any future variant is a separately named hypothesis with its own rationale and predeclared evaluation—not a rescue edit to v1.
- A weak or negative result is a valid research outcome.
