import numpy as np
import pandas as pd
import pytest

from tools.portfolio_regime_robustness import (
    analyze_result, classify_regimes, regime_metrics,
)


def test_regime_labels_use_only_prior_returns():
    idx = pd.date_range("2026-01-01", periods=80, freq="D", tz="UTC")
    returns = pd.Series(np.linspace(-0.01, 0.01, len(idx)), index=idx)
    baseline = classify_regimes(returns, lookback_days=10)
    changed = returns.copy()
    changed.iloc[50] = 5.0
    after_shock = classify_regimes(changed, lookback_days=10)
    # Today's return is excluded from today's label; it can affect later labels.
    assert baseline.loc[idx[50]].equals(after_shock.loc[idx[50]])
    # Trend is available after one lookback; the expanding volatility baseline\n    # needs a second lookback before it can classify the day.\n    assert pd.isna(baseline.loc[idx[19], "volatility_regime"])\n    assert baseline.loc[idx[19], "trend_regime"] == "bear"


def test_regime_classifier_rejects_short_lookback():
    returns = pd.Series([0.1, -0.1])
    with pytest.raises(ValueError, match="lookback_days"):
        classify_regimes(returns, lookback_days=1)


def test_regime_metrics_report_sample_size_and_compounded_return():
    idx = pd.date_range("2026-03-01", periods=4, freq="D", tz="UTC")
    returns = pd.Series([0.10, -0.10, 0.05, 0.05], index=idx)
    labels = pd.DataFrame({
        "trend_regime": ["bull", "bull", "bear", "bear"],
        "volatility_regime": ["low_vol"] * 4,
    }, index=idx)
    rows = regime_metrics(returns, labels, "frozen", "test")
    assert len(rows) == 2
    bull = next(row for row in rows if row["trend_regime"] == "bull")
    assert bull["days"] == 2
    assert bull["positive_days"] == 1
    assert bull["compounded_return"] == pytest.approx(-0.01)


def test_analyze_result_includes_xrp_exclusion_comparison():
    idx = pd.date_range("2026-01-01", periods=100, freq="D", tz="UTC")
    data = pd.DataFrame({
        "BTC-USDT-SWAP": np.sin(np.arange(100)) * 0.01,
        "SOL-USDT-SWAP": np.full(100, 0.001),
        "BNB-USDT-SWAP": np.full(100, -0.001),
        "XRP-USDT-SWAP": np.full(100, -0.02),
    }, index=idx)
    result = {"returns": data}
    rows = analyze_result(result, "breakout_slow_giveback", lookback_days=10)
    portfolios = {row["portfolio"] for row in rows}
    assert "equal_weight_4_asset" in portfolios
    assert "equal_weight_ex_xrp" in portfolios
    assert {"BTC", "SOL", "BNB", "XRP"}.issubset(portfolios)
    assert all(row["days"] > 0 for row in rows)
