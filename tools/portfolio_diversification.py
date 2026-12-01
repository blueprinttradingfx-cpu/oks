#!/usr/bin/env python3
"""Cross-instrument correlation and static equal-weight portfolio study on frozen strategies.

Uses BTC/SOL/BNB/XRP 2026 caches. A 60-day lower/higher-timeframe warm-up is excluded
from scoring. Funding is disabled for all sleeves so incomplete funding caches do not
create inconsistent cross-asset comparisons. Portfolio weights are fixed at 25% initially;
there is no periodic rebalancing between sleeves.
"""
import argparse
import csv
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402
from tools.out_of_time import _test_plan  # noqa: E402

ASSETS = {
    "BTC-USDT-SWAP": "data",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
STRATEGIES = {
    "breakout_slow_giveback": "strategies/giveback/breakout_slow.yaml",
    "breakout_slow_baseline": "strategies/families/breakout_slow.yaml",
    "breakout_conservative_giveback": "strategies/giveback/breakout_conservative.yaml",
    "breakout_conservative_baseline": "strategies/families/breakout_conservative.yaml",
}


def daily_curve(equity, initial_equity):
    s = pd.Series(
        equity["equity"].to_numpy(float),
        index=pd.to_datetime(equity["timestamp"], utc=True),
    )
    daily = (s / float(initial_equity)).resample("1D").last().dropna()
    if daily.empty:
        raise ValueError("empty daily equity curve")
    return daily


def daily_returns(curve):
    r = curve.pct_change()
    r.iloc[0] = curve.iloc[0] - 1.0  # first scored day relative to flat initial capital
    return r


def static_equal_weight_curve(curves):
    """Combine normalized sleeve equity curves using fixed initial weights."""
    frame = curves if isinstance(curves, pd.DataFrame) else pd.DataFrame(curves)
    if frame.empty or frame.isna().any().any():
        raise ValueError("all portfolio sleeves must have identical complete daily coverage")
    return frame.mean(axis=1)


def leave_one_out_portfolios(curves):
    """Return equal-weight fixed-initial-allocation curves for every leave-one-asset-out subset."""
    names = list(curves.columns)
    if len(names) < 3:
        raise ValueError("leave-one-out analysis requires at least three asset sleeves")
    out = {}
    for excluded in names:
        included = [name for name in names if name != excluded]
        label = "EQUAL_WEIGHT_EX_" + excluded.replace("-USDT-SWAP", "")
        out[label] = static_equal_weight_curve(curves[included])
    return out


def rolling_correlations(returns, window_days=60):
    """Pairwise rolling daily-return correlations; incomplete windows are intentionally omitted."""
    if not isinstance(window_days, int) or window_days < 2:
        raise ValueError("window_days must be an integer >= 2")
    rows = []
    for left, right in combinations(returns.columns, 2):
        values = returns[left].rolling(window_days, min_periods=window_days).corr(returns[right])
        rows.extend(
            {"window_end": timestamp.isoformat(), "asset_a": left, "asset_b": right,
             "window_days": window_days, "daily_return_correlation": float(value)}
            for timestamp, value in values.dropna().items()
        )
    return pd.DataFrame(rows, columns=[
        "window_end", "asset_a", "asset_b", "window_days", "daily_return_correlation"
    ])


def _curve_metrics(curve):
    initial = pd.Series([1.0], index=[curve.index[0] - pd.Timedelta(days=1)])
    full = pd.concat([initial, curve])
    dd = full / full.cummax() - 1.0
    r = daily_returns(curve)
    sd = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    sharpe = float(r.mean() / sd * np.sqrt(365.0)) if sd > 1e-12 else None
    return {
        "net_return": float(curve.iloc[-1] - 1.0),
        "daily_max_drawdown": float(dd.min()),
        "daily_sharpe": sharpe,
        "positive_days": int((r > 0).sum()),
        "days": int(len(r)),
    }


def build_study(strategy_path, start, end, warmup_days):
    curves, asset_metrics = {}, {}
    warmup_start = start - pd.Timedelta(days=warmup_days)
    for instrument, data_dir in ASSETS.items():
        cfg = E.load_config(ROOT / strategy_path)
        cfg["data"]["instrument"] = instrument
        cfg["data"]["start"] = warmup_start.isoformat()
        cfg["data"]["end"] = end.isoformat()
        cfg["costs"]["funding"]["mode"] = "none"
        cfg["_warmup_days"] = warmup_days
        df, htf = E.load_data(cfg, ROOT / data_dir)
        plan = _test_plan(cfg, df, htf, start, end)
        metrics, _, equity = E.simulate(plan, cfg, funding=None)
        curve = daily_curve(equity, cfg["risk"]["initial_equity"])
        curves[instrument] = curve
        asset_metrics[instrument] = {"engine": metrics, "daily": _curve_metrics(curve)}
    frame = pd.DataFrame(curves)
    if frame.empty or len(frame.columns) != len(ASSETS):
        raise ValueError("could not align daily returns across all four instruments")
    portfolio_curve = static_equal_weight_curve(frame)  # fixed initial 25% weights; no daily rebalancing
    returns = frame.apply(daily_returns)
    portfolio = _curve_metrics(portfolio_curve)
    return {
        "curves": frame,
        "returns": returns,
        "correlation": returns.corr(),
        "asset_metrics": asset_metrics,
        "portfolio_metrics": portfolio,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start", default="2026-03-02")
    p.add_argument("--end", default="2026-11-27", help="exclusive UTC end")
    p.add_argument("--warmup-days", type=int, default=60)
    p.add_argument("--metrics-output", default="results/portfolio_metrics_2026.csv")
    p.add_argument("--correlation-output", default="results/portfolio_correlation_2026.csv")
    p.add_argument("--rolling-correlation-output", default="results/portfolio_rolling_correlation_2026.csv")
    p.add_argument("--rolling-window-days", type=int, default=60)
    a = p.parse_args()
    if a.warmup_days <= 0:
        p.error("--warmup-days must be positive")
    if a.rolling_window_days < 2:
        p.error("--rolling-window-days must be at least 2")
    start, end = pd.Timestamp(a.start), pd.Timestamp(a.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end:
        p.error("--start must be before --end")

    metric_rows, corr_rows, rolling_corr_rows = [], [], []
    for name, path in STRATEGIES.items():
        result = build_study(path, start, end, a.warmup_days)
        result["rolling_correlation"] = rolling_correlations(
            result["returns"], window_days=a.rolling_window_days
        )
        pm = result["portfolio_metrics"]
        print(f"\n{name}: equal-weight portfolio return={pm['net_return'] * 100:.1f}% "
              f"daily MDD={pm['daily_max_drawdown'] * 100:.1f}% "
              f"daily Sharpe={pm['daily_sharpe']}")
        for instrument, values in result["asset_metrics"].items():
            m, daily = values["engine"], values["daily"]
            metric_rows.append({
                "strategy": name, "asset": instrument, "net_return": daily["net_return"],
                "max_drawdown": daily["daily_max_drawdown"], "sharpe": daily["daily_sharpe"],
                "trades": m["trades"],
            })
            print(f"  {instrument:16s} return={daily['net_return'] * 100:7.1f}% "
                  f"dailyMDD={daily['daily_max_drawdown'] * 100:7.1f}% trades={m['trades']:4d}")
        metric_rows.append({
            "strategy": name, "asset": "EQUAL_WEIGHT_4_ASSET",
            "net_return": pm["net_return"], "max_drawdown": pm["daily_max_drawdown"],
            "sharpe": pm["daily_sharpe"], "trades": None,
        })
        for label, subset_curve in leave_one_out_portfolios(result["curves"]).items():
            subset_metrics = _curve_metrics(subset_curve)
            metric_rows.append({
                "strategy": name, "asset": label,
                "net_return": subset_metrics["net_return"],
                "max_drawdown": subset_metrics["daily_max_drawdown"],
                "sharpe": subset_metrics["daily_sharpe"], "trades": None,
            })
        rolling_corr_rows.extend(
            {"strategy": name, **row}
            for row in result["rolling_correlation"].to_dict("records")
        )
        corr = result["correlation"]
        for left in corr.columns:
            for right in corr.columns:
                corr_rows.append({"strategy": name, "asset_a": left, "asset_b": right,
                                  "daily_return_correlation": float(corr.loc[left, right])})

    outputs = (
        (a.metrics_output, metric_rows, ["strategy", "asset", "net_return", "max_drawdown", "sharpe", "trades"]),
        (a.correlation_output, corr_rows, ["strategy", "asset_a", "asset_b", "daily_return_correlation"]),
        (a.rolling_correlation_output, rolling_corr_rows,
         ["strategy", "window_end", "asset_a", "asset_b", "window_days", "daily_return_correlation"]),
    )
    for path, rows, fields in outputs:
        output = Path(path)
        if not output.is_absolute():
            output = ROOT / output
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
