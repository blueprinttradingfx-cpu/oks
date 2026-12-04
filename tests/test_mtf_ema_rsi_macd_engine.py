"""Shared-engine integration tests for the EMA/RSI/MACD MTF family."""
import numpy as np
import pandas as pd
import pytest

import strategy_engine as eng


def _frame(index, slope):
    close = 100.0 + np.arange(len(index), dtype=float) * slope + np.sin(np.arange(len(index)) / 5)
    return pd.DataFrame({
        "open": close - 0.05,
        "high": close + 0.4,
        "low": close - 0.4,
        "close": close,
        "vol_contracts": 100.0,
    }, index=index)


def _config(timeframe="15m", higher="1H", overlay=None, variant="MTF-A"):
    cfg = {
        "strategy_id": "mtf_engine_test",
        "data": {
            "instrument": "BTC-USDT-SWAP",
            "timeframe": timeframe,
            "higher_timeframe": higher,
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-01-05T00:00:00Z",
        },
        "signals": {
            "type": "mtf_ema_rsi_macd",
            "variant": variant,
        },
        "exits": {"atr_period": 14, "stop_atr": 2.0},
        "risk": {"equity_fraction": 1.0, "initial_equity": 10000.0},
        "costs": {"fee_per_side": 0.0005, "slippage_per_side": 0.0002},
    }
    if overlay is not None:
        cfg["signals"]["overlay"] = overlay
    return eng.validate_config(cfg)


def test_mtf_config_accepts_optional_overlay_and_supported_pairs():
    cfg = _config()
    assert cfg["signals"]["overlay"] is None
    assert cfg["data"]["timeframe"] == "15m"
    assert _config("5m", "15m")["data"]["higher_timeframe"] == "15m"
    assert _config(overlay="ADX")["signals"]["overlay"] == "ADX"


@pytest.mark.parametrize(("timeframe", "higher"), [("1H", "15m"), ("5m", "1H"), ("15m", "5m")])
def test_mtf_config_rejects_unsupported_or_reversed_pairs(timeframe, higher):
    raw = {
        "strategy_id": "bad_mtf",
        "data": {"instrument": "BTC-USDT-SWAP", "timeframe": timeframe, "higher_timeframe": higher,
                 "start": "2026-01-01T00:00:00Z", "end": "2026-01-05T00:00:00Z"},
        "signals": {"type": "mtf_ema_rsi_macd", "variant": "MTF-A"},
        "exits": {"atr_period": 14, "stop_atr": 2.0},
        "risk": {"equity_fraction": 1.0, "initial_equity": 10000.0},
        "costs": {"fee_per_side": 0.0005, "slippage_per_side": 0.0002},
    }
    with pytest.raises(eng.ConfigError, match="MTF EMA/RSI/MACD supports only"):
        eng.validate_config(raw)


def test_mtf_family_flows_through_shared_signal_and_position_pipeline():
    cfg = _config()
    higher_idx = pd.date_range("2026-01-01", periods=110, freq="1h", tz="UTC")
    entry_idx = pd.date_range("2026-01-01", periods=440, freq="15min", tz="UTC")
    higher = _frame(higher_idx, 0.2)
    entry = _frame(entry_idx, 0.05)

    signal = eng.build_signals(entry, higher, cfg)
    assert len(signal) == len(entry)
    assert signal.index.equals(entry.index)
    assert {"higher_bias", "higher_ema_bull", "long_entry", "short_entry", "long_exit",
            "short_exit", "mtf_ready", "raw_target", "target"} <= set(signal)
    assert set(signal.raw_target.unique()) <= {-1, 0, 1}
    assert set(signal.target.unique()) <= {-1, 0, 1}

    plan = eng.build_positions(signal, cfg)
    assert plan.exec_pos.iloc[0] == 0
    np.testing.assert_array_equal(plan.exec_pos.iloc[1:].to_numpy(), signal.target.iloc[:-1].to_numpy())


def test_mtf_volume_overlay_requires_contract_volume_in_shared_engine():
    cfg = _config(overlay="VOL")
    higher_idx = pd.date_range("2026-01-01", periods=110, freq="1h", tz="UTC")
    entry_idx = pd.date_range("2026-01-01", periods=440, freq="15min", tz="UTC")
    higher = _frame(higher_idx, 0.2)
    entry = _frame(entry_idx, 0.05).drop(columns="vol_contracts")
    with pytest.raises(eng.DataError, match="VOL overlay requires vol_contracts"):
        eng.build_signals(entry, higher, cfg)



def test_mtf_position_exits_on_entry_timeframe_reversal_not_weakened_full_bias():
    from mtf_ema_rsi_macd import build_position_targets

    events = pd.DataFrame({
        "long_entry": [True, False, False, False, False],
        "short_entry": [False, False, False, True, False],
        "long_exit": [False, False, True, False, False],
        "short_exit": [False, False, False, False, False],
        "higher_ema_bull": [True, True, True, False, False],
        "higher_ema_bear": [False, False, False, True, True],
        # The full entry bias may weaken without invalidating the HTF EMA regime.
        "higher_bias": [1, 0, 1, -1, -1],
    })
    np.testing.assert_array_equal(build_position_targets(events), [1, 1, 0, -1, -1])


@pytest.mark.parametrize("exit_column", ["long_exit", "higher_ema_bull"])
def test_mtf_long_position_closes_on_explicit_exit_or_htf_ema_invalidation(exit_column):
    from mtf_ema_rsi_macd import build_position_targets

    events = pd.DataFrame({
        "long_entry": [True, False, False],
        "short_entry": [False, False, False],
        "long_exit": [False, False, False],
        "short_exit": [False, False, False],
        "higher_ema_bull": [True, True, True],
        "higher_ema_bear": [False, False, False],
    })
    if exit_column == "long_exit":
        events.loc[1, "long_exit"] = True
    else:
        events.loc[1, "higher_ema_bull"] = False
    np.testing.assert_array_equal(build_position_targets(events), [1, 0, 0])


def test_mtf_config_rejects_missing_or_changed_frozen_atr_stop():
    raw = {
        "strategy_id": "bad_mtf_exit",
        "data": {"instrument": "BTC-USDT-SWAP", "timeframe": "15m", "higher_timeframe": "1H",
                 "start": "2026-01-01T00:00:00Z", "end": "2026-01-05T00:00:00Z"},
        "signals": {"type": "mtf_ema_rsi_macd", "variant": "MTF-A"},
        "exits": {"atr_period": 14, "stop_atr": 1.5},
        "risk": {"equity_fraction": 1.0, "initial_equity": 10000.0},
        "costs": {"fee_per_side": 0.0005, "slippage_per_side": 0.0002},
    }
    with pytest.raises(eng.ConfigError, match="requires exits.stop_atr = 2.0"):
        eng.validate_config(raw)
