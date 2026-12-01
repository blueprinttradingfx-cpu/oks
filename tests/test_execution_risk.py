"""Regression tests for the explicit margin proxy and execution-cost stress helper."""
import pytest

import strategy_engine as E
from helpers import cfg, frame
from tools.execution_cost_sensitivity import run_scenario


def valid(**sections):
    return E.validate_config(cfg(**sections))


def test_leverage_above_one_requires_explicit_margin_model():
    with pytest.raises(E.ConfigError, match="risk.margin_model"):
        valid(execution={"leverage": 2})


def test_fixed_mmr_proxy_liquidates_on_intrabar_adverse_extreme_and_charges_fee():
    # 10x long: low=90.4 gives account equity 400, below MMR 452; 0.1% liquidation fee = 90.4.
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    df.loc[df.index[2], "low"] = 90.4
    c = valid(
        execution={"leverage": 10},
        risk={"margin_model": "fixed_mmr_candle_proxy", "maintenance_margin_rate": 0.005},
        costs={"liquidation_fee_rate": 0.001},
    )
    plan = E.build_positions(df, c)
    m, trades, equity = E.simulate(plan, c)
    assert trades.loc[0, "exit_reason"] == "liquidated"
    assert trades.loc[0, "exit_price"] == pytest.approx(90.4)
    assert trades.loc[0, "fees"] == pytest.approx(90.4)
    assert m["final_equity"] == pytest.approx(309.6)
    assert equity["equity"].iloc[3:].to_list() == pytest.approx([309.6, 309.6])
    assert m["exposure"] == pytest.approx(0.5)
    assert m["margin_model"] == "fixed_mmr_candle_proxy"


def test_fixed_mmr_proxy_does_not_liquidate_when_worst_equity_exceeds_maintenance():
    df = frame([100, 100, 100, 100], target=[1, 1, 1, 1])
    df.loc[df.index[2], "low"] = 91.0
    c = valid(execution={"leverage": 10}, risk={"margin_model": "fixed_mmr_candle_proxy"})
    m, trades, _ = E.simulate(E.build_positions(df, c), c)
    assert len(trades) == 1
    assert trades.loc[0, "exit_reason"] == "end_of_data"
    assert m["final_equity"] == pytest.approx(10000.0)


def test_execution_cost_stress_reduces_return_for_same_frozen_execution_plan():
    c = valid()
    df = frame([100, 100, 110, 110], target=[1, 1, 0, 0])
    plan = E.build_positions(df, c)
    base = run_scenario(plan, c, None, fee=0.0, slippage=0.0)
    stressed = run_scenario(plan, c, None, fee=0.001, slippage=0.001)
    assert stressed["net_return"] < base["net_return"]
    assert stressed["total_fees"] > base["total_fees"]


def test_fixed_mmr_proxy_uses_adverse_high_for_short_positions():
    df = frame([100, 100, 100, 100], target=[-1, -1, -1, -1])
    df.loc[df.index[2], "high"] = 109.6
    c = valid(
        execution={"leverage": 10},
        risk={"margin_model": "fixed_mmr_candle_proxy", "maintenance_margin_rate": 0.005},
        costs={"liquidation_fee_rate": 0.001},
    )
    m, trades, _ = E.simulate(E.build_positions(df, c), c)
    assert trades.loc[0, "exit_reason"] == "liquidated"
    assert trades.loc[0, "exit_price"] == pytest.approx(109.6)
    assert m["final_equity"] == pytest.approx(290.4)


def test_slippage_per_side_must_be_less_than_one():
    with pytest.raises(E.ConfigError, match="slippage_per_side"):
        valid(costs={"slippage_per_side": 1.0})
