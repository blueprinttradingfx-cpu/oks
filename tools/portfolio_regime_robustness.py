#!/usr/bin/env python3
"""Causal, descriptive regime robustness for the frozen 2026 cross-asset study.

Regimes use information available before each scored day: prior 30-day BTC
return sign and prior 30-day BTC realized volatility versus its expanding
historical median. This is a diagnostic segmentation, not an optimized
allocation rule or a deployable regime classifier.
"""
import argparse
import csv
from pathlib import Path

import pandas as pd

from tools.portfolio_diversification import (
    STRATEGIES, _curve_metrics, build_study, daily_returns,
)

ROOT = Path(__file__).resolve().parents[1]


def classify_regimes(btc_returns, lookback_days=30):
    """Return lagged trend/volatility labels; current-day return is never used."""
    if not isinstance(lookback_days, int) or lookback_days < 2:
        raise ValueError("lookback_days must be an integer >= 2")
    trailing_return = (1.0 + btc_returns).rolling(
        lookback_days, min_periods=lookback_days
    ).apply(lambda x: x.prod() - 1.0, raw=True).shift(1)
    trailing_vol = btc_returns.rolling(
        lookback_days, min_periods=lookback_days
    ).std(ddof=1).shift(1)
    vol_reference = trailing_vol.expanding(min_periods=lookback_days).median().shift(1)
    labels = pd.DataFrame(index=btc_returns.index)
    labels["trend_regime"] = pd.Series(index=labels.index, dtype="object")
    labels.loc[trailing_return > 0, "trend_regime"] = "bull"
    labels.loc[trailing_return <= 0, "trend_regime"] = "bear"
    labels["volatility_regime"] = pd.Series(index=labels.index, dtype="object")
    labels.loc[trailing_vol > vol_reference, "volatility_regime"] = "high_vol"
    labels.loc[trailing_vol <= vol_reference, "volatility_regime"] = "low_vol"
    return labels


def regime_metrics(returns, labels, strategy, portfolio_name):
    rows = []
    joined = pd.concat([returns.rename("daily_return"), labels], axis=1).dropna()
    for (trend, volatility), group in joined.groupby(
        ["trend_regime", "volatility_regime"], sort=True
    ):
        curve = (1.0 + group["daily_return"]).cumprod()
        metrics = _curve_metrics(curve)
        rows.append({
            "strategy": strategy,
            "portfolio": portfolio_name,
            "trend_regime": trend,
            "volatility_regime": volatility,
            "days": len(group),
            "positive_days": int((group["daily_return"] > 0).sum()),
            "mean_daily_return": float(group["daily_return"].mean()),
            "compounded_return": metrics["net_return"],
            "within_regime_max_drawdown": metrics["daily_max_drawdown"],
        })
    return rows


def analyze_result(result, strategy, lookback_days):
    asset_returns = result["returns"]
    labels = classify_regimes(asset_returns["BTC-USDT-SWAP"], lookback_days)
    rows = []
    full = asset_returns.mean(axis=1)
    rows.extend(regime_metrics(full, labels, strategy, "equal_weight_4_asset"))
    without_xrp = asset_returns.drop(columns=["XRP-USDT-SWAP"]).mean(axis=1)
    rows.extend(regime_metrics(without_xrp, labels, strategy, "equal_weight_ex_xrp"))
    for asset in asset_returns.columns:
        rows.extend(regime_metrics(
            asset_returns[asset], labels, strategy, asset.replace("-USDT-SWAP", "")
        ))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="2026-03-02")
    parser.add_argument("--end", default="2026-11-27", help="exclusive UTC end")
    parser.add_argument("--warmup-days", type=int, default=60)
    parser.add_argument("--regime-lookback-days", type=int, default=30)
    parser.add_argument("--output", default="results/portfolio_regime_robustness_2026.csv")
    args = parser.parse_args()
    if args.warmup_days <= 0:
        parser.error("--warmup-days must be positive")
    if args.regime_lookback_days < 2:
        parser.error("--regime-lookback-days must be at least 2")
    start, end = pd.Timestamp(args.start), pd.Timestamp(args.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end:
        parser.error("--start must be before --end")

    rows = []
    for strategy, path in STRATEGIES.items():
        result = build_study(path, start, end, args.warmup_days)
        rows.extend(analyze_result(result, strategy, args.regime_lookback_days))
    output = Path(args.output)
    if not output.is_absolute():
        output = ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "strategy", "portfolio", "trend_regime", "volatility_regime", "days",
        "positive_days", "mean_daily_return", "compounded_return",
        "within_regime_max_drawdown",
    ]
    with output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} regime slices to {output}")


if __name__ == "__main__":
    main()
