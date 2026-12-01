import pandas as pd
import pytest

from tools.portfolio_diversification import (
    daily_returns, static_equal_weight_curve, _curve_metrics,
    leave_one_out_portfolios, rolling_correlations,
)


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



def test_leave_one_out_portfolios_returns_every_three_asset_fixed_weight_subset():
    idx = pd.date_range("2026-03-02", periods=2, freq="D", tz="UTC")
    curves = pd.DataFrame({
        "BTC": [1.10, 1.21],
        "SOL": [0.90, 0.81],
        "BNB": [1.00, 1.05],
        "XRP": [0.80, 0.72],
    }, index=idx)
    subsets = leave_one_out_portfolios(curves)
    assert set(subsets) == {
        "EQUAL_WEIGHT_EX_BTC", "EQUAL_WEIGHT_EX_SOL",
        "EQUAL_WEIGHT_EX_BNB", "EQUAL_WEIGHT_EX_XRP",
    }
    assert subsets["EQUAL_WEIGHT_EX_XRP"].iloc[0] == pytest.approx(1.0)
    assert subsets["EQUAL_WEIGHT_EX_XRP"].iloc[1] == pytest.approx((1.21 + 0.81 + 1.05) / 3)


def test_rolling_correlations_are_pairwise_and_omit_incomplete_windows():
    idx = pd.date_range("2026-03-02", periods=5, freq="D", tz="UTC")
    returns = pd.DataFrame({
        "BTC": [1, 2, 3, 4, 5],
        "SOL": [2, 4, 6, 8, 10],
        "XRP": [5, 4, 3, 2, 1],
    }, index=idx, dtype=float)
    result = rolling_correlations(returns, window_days=3)
    assert len(result) == 3 * 3  # three pairs, three complete rolling windows each
    btc_sol = result[(result["asset_a"] == "BTC") & (result["asset_b"] == "SOL")]
    btc_xrp = result[(result["asset_a"] == "BTC") & (result["asset_b"] == "XRP")]
    assert btc_sol["daily_return_correlation"].to_list() == pytest.approx([1.0] * 3)
    assert btc_xrp["daily_return_correlation"].to_list() == pytest.approx([-1.0] * 3)
    assert result["window_days"].eq(3).all()


@pytest.mark.parametrize("window", [0, 1, -1])
def test_rolling_correlations_reject_invalid_window(window):
    returns = pd.DataFrame({"BTC": [0.1, 0.2], "SOL": [0.2, 0.1]})
    with pytest.raises(ValueError, match="window_days"):
        rolling_correlations(returns, window_days=window)


def test_leave_one_out_requires_at_least_three_assets():
    curves = pd.DataFrame({"BTC": [1.0, 1.1], "SOL": [1.0, 0.9]})
    with pytest.raises(ValueError, match="at least three"):
        leave_one_out_portfolios(curves)
