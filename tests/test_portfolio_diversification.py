import pandas as pd
import pytest

from tools.portfolio_diversification import daily_returns, static_equal_weight_curve, _curve_metrics


def test_daily_returns_includes_first_scored_day_from_flat_initial_capital():
    idx = pd.date_range("2026-03-02", periods=2, freq="D", tz="UTC")
    curve = pd.Series([1.10, 1.21], index=idx)
    returns = daily_returns(curve)
    assert returns.iloc[0] == pytest.approx(0.10)
    assert returns.iloc[1] == pytest.approx(0.10)


def test_static_equal_weight_portfolio_uses_fixed_initial_weights():
    idx = pd.date_range("2026-03-02", periods=2, freq="D", tz="UTC")
    curves = pd.DataFrame({"BTC": [1.10, 1.21], "SOL": [0.90, 0.81]}, index=idx)
    portfolio = static_equal_weight_curve(curves)
    assert portfolio.to_list() == pytest.approx([1.0, 1.01])
    metrics = _curve_metrics(portfolio)
    assert metrics["net_return"] == pytest.approx(0.01)
    assert metrics["daily_max_drawdown"] == pytest.approx(0.0)


def test_static_portfolio_refuses_missing_daily_coverage():
    idx = pd.date_range("2026-03-02", periods=2, freq="D", tz="UTC")
    curves = pd.DataFrame({"BTC": [1.01, 1.02], "SOL": [1.0, None]}, index=idx)
    with pytest.raises(ValueError, match="identical complete daily coverage"):
        static_equal_weight_curve(curves)
