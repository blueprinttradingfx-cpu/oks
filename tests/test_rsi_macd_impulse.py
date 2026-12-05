"""Deterministic tests for the frozen RSI regime-break / MACD impulse family."""
import copy

import numpy as np
import pandas as pd
import pytest

import signals as sg
import strategy_engine as eng
from helpers import BASE_CFG


def test_macd_returns_line_signal_and_histogram():
    close = pd.Series(np.arange(1.0, 80.0))
    line, signal, hist = sg.macd(close)
    assert len(line) == len(signal) == len(hist) == len(close)
    assert line.iloc[-1] > 0
    assert hist.iloc[-1] == pytest.approx(line.iloc[-1] - signal.iloc[-1])
    assert line.iloc[:25].isna().all()


def test_rsi_cross_is_entry_and_histogram_expansion_confirms(monkeypatch):
    idx = pd.date_range("2026-01-01", periods=7, freq="15min", tz="UTC")
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0,
                       "close": 100.0}, index=idx)
    strength = pd.Series([50, 54, 56, 58, 57, 49, 56], index=idx, dtype=float)
    hist = pd.Series([-0.1, -0.02, 0.05, 0.10, 0.08, -0.03, 0.02], index=idx)
    monkeypatch.setattr(sg, "rsi", lambda close, period: strength)
    monkeypatch.setattr(sg, "macd", lambda close, fast, slow, signal:
                        (hist, hist * 0.0, hist))
    got = sg.FAMILIES["rsi_macd_impulse"].raw_target(
        df, {}, np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    # Entry at RSI's 55 cross with rising positive histogram; exit when histogram
    # turns non-positive; a fresh RSI cross is required before re-entry.
    assert got.tolist() == [0, 0, 1, 1, 1, 0, 1]


def test_rsi_cross_without_macd_confirmation_does_not_enter(monkeypatch):
    idx = pd.date_range("2026-01-01", periods=4, freq="15min", tz="UTC")
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0,
                       "close": 100.0}, index=idx)
    strength = pd.Series([50, 54, 56, 57], index=idx, dtype=float)
    hist = pd.Series([-0.1, -0.02, 0.03, 0.02], index=idx)
    monkeypatch.setattr(sg, "rsi", lambda close, period: strength)
    monkeypatch.setattr(sg, "macd", lambda close, fast, slow, signal:
                        (hist, hist * 0.0, hist))
    got = sg.FAMILIES["rsi_macd_impulse"].raw_target(
        df, {}, np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    assert got.tolist() == [0, 0, 1, 1]


def test_short_signal_is_directionally_mirrored(monkeypatch):
    idx = pd.date_range("2026-01-01", periods=5, freq="15min", tz="UTC")
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0,
                       "close": 100.0}, index=idx)
    strength = pd.Series([50, 46, 44, 42, 51], index=idx, dtype=float)
    hist = pd.Series([0.1, 0.02, -0.05, -0.10, 0.03], index=idx)
    monkeypatch.setattr(sg, "rsi", lambda close, period: strength)
    monkeypatch.setattr(sg, "macd", lambda close, fast, slow, signal:
                        (hist, hist * 0.0, hist))
    got = sg.FAMILIES["rsi_macd_impulse"].raw_target(
        df, {}, np.ones(len(df), dtype=bool), np.ones(len(df), dtype=bool))
    assert got.tolist() == [0, 0, -1, -1, 0]


def test_config_accepts_frozen_mtf_contract():
    cfg = copy.deepcopy(BASE_CFG)
    cfg["strategy_id"] = "rsi_macd_impulse_v1"
    cfg["data"].update(timeframe="15m", higher_timeframe="1H")
    cfg["signals"] = {
        "type": "rsi_macd_impulse",
        "higher_timeframe": {"fast_ema": 50, "slow_ema": 200,
                             "require_alignment": True, "mode": "trend_follow"},
    }
    cfg["exits"] = {"atr_period": 14, "stop_atr": 2.5}
    checked = eng.validate_config(cfg)
    assert checked["signals"]["type"] == "rsi_macd_impulse"
    assert checked["data"]["timeframe"] == "15m"
    assert checked["data"]["higher_timeframe"] == "1H"
