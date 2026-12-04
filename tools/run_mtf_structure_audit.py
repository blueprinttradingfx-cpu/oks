#!/usr/bin/env python3
"""Run a four-asset MTF signal/execution integration audit (not a profitability backtest).

The report uses the frozen 2026-03-02 through 2026-11-27 evaluation window and
60 calendar days of indicator warm-up. It reports closed trades and outstanding
state from the standalone one-unit simulator. Funding coverage is reported but
funding cashflows and portfolio-level sizing are NOT applied; results must not
be described as fully net returns or compared with portfolio baseline returns.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import strategy_engine as E  # noqa: E402
from mtf_structure_break import build_setup_table  # noqa: E402
from mtf_structure_execution import simulate_execution  # noqa: E402

ASSETS = {
    "BTC-USDT-SWAP": "data",
    "SOL-USDT-SWAP": "data_sol",
    "BNB-USDT-SWAP": "data_bnb",
    "XRP-USDT-SWAP": "data_xrp",
}
TIMEFRAMES = {"5m": 5, "15m": 15, "1H": 60}
START_DEFAULT = "2026-03-02"
END_DEFAULT = "2026-11-27"


def load_frame(data_dir: Path, instrument: str, timeframe: str) -> pd.DataFrame:
    frame = E._read_candles(
        E._candle_files(data_dir, instrument, timeframe),
        E.TF_MINUTES[timeframe],
    )
    required = {"open", "high", "low", "close"}
    missing = required - set(frame.columns)
    if missing:
        raise E.DataError(f"{instrument} {timeframe}: missing OHLC columns {sorted(missing)}")
    step = pd.Timedelta(minutes=TIMEFRAMES[timeframe])
    if frame.index.tz is None or str(frame.index.tz) != "UTC":
        raise E.DataError(f"{instrument} {timeframe}: timestamps must be UTC")
    if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
        raise E.DataError(f"{instrument} {timeframe}: timestamps must be unique and increasing")
    if len(frame) < 2 or frame.index.to_series().diff().dropna().ne(step).any():
        raise E.DataError(f"{instrument} {timeframe}: cache has gaps or irregular intervals")
    return frame


def validate_window(frame: pd.DataFrame, timeframe: str, warmup_start: pd.Timestamp,
                    start: pd.Timestamp, end: pd.Timestamp) -> None:
    step = pd.Timedelta(minutes=TIMEFRAMES[timeframe])
    expected_last = end - step
    if frame.index[0] > warmup_start:
        raise E.DataError(
            f"{timeframe}: insufficient warm-up; first cache candle {frame.index[0]}, "
            f"need at or before {warmup_start}"
        )
    if start not in frame.index:
        raise E.DataError(f"{timeframe}: evaluation start {start} is not an exact candle boundary")
    if expected_last not in frame.index:
        raise E.DataError(
            f"{timeframe}: cache does not reach final evaluation candle {expected_last}"
        )


def funding_coverage(funding: pd.Series, start: pd.Timestamp,
                     end: pd.Timestamp) -> tuple[int, int, float]:
    """Coverage against the repository's standard 00:00/08:00/16:00 UTC schedule."""
    expected = pd.date_range(start.ceil("8h"), end, freq="8h", inclusive="left")
    # The standard schedule is anchored to UTC midnight; date_range's 8h
    # frequency preserves that anchor for these UTC boundaries.
    if len(expected) == 0:
        return 0, 0, float("nan")
    have = pd.DatetimeIndex(funding.index) if funding is not None else pd.DatetimeIndex([])
    covered = int(expected.isin(have).sum())
    return covered, len(expected), covered / len(expected)


def audit_asset(instrument: str, folder: str, start: pd.Timestamp,
                end: pd.Timestamp, warmup_days: int) -> dict:
    data_dir = ROOT / folder
    warmup_start = start - pd.Timedelta(days=warmup_days)
    frames = {
        tf: load_frame(data_dir, instrument, tf)
        for tf in ("5m", "15m", "1H")
    }
    for tf, frame in frames.items():
        validate_window(frame, tf, warmup_start, start, end)

    # All three frames retain warm-up data so EMA/MACD/RSI/ATR are initialized
    # before scoring. Only completed 5m decisions inside the evaluation period
    # are passed to execution; the first decision is start + 5m.
    signal_table = build_setup_table(frames["5m"], frames["15m"], frames["1H"])
    decision_start = start + pd.Timedelta(minutes=5)
    scored = signal_table.loc[
        (signal_table.index >= decision_start) & (signal_table.index <= end)
    ].copy()
    if scored.empty or scored.index[0] != decision_start or scored.index[-1] != end:
        raise E.DataError(
            f"{instrument}: scored 5m decision window is incomplete "
            f"({scored.index.min() if not scored.empty else 'empty'} to "
            f"{scored.index.max() if not scored.empty else 'empty'})"
        )

    funding = E.load_funding({
        "data": {"instrument": instrument},
        "costs": {"funding": {"mode": "cached_when_available"}},
    }, data_dir)
    covered, expected, coverage = funding_coverage(funding, start, end)
    trades = simulate_execution(scored)
    open_position = trades.attrs.get("open_position")
    pending_entry = trades.attrs.get("pending_entry")

    signals = scored["entry_signal"]
    longs = int((signals == 1).sum())
    shorts = int((signals == -1).sum())
    closed = len(trades)
    wins_before_funding = int((trades["net_pnl_per_unit"] > 0).sum()) if closed else 0
    gross_profit = float(trades.loc[trades["net_pnl_per_unit"] > 0, "net_pnl_per_unit"].sum()) if closed else 0.0
    gross_loss = float(-trades.loc[trades["net_pnl_per_unit"] < 0, "net_pnl_per_unit"].sum()) if closed else 0.0
    profit_factor_before_funding = gross_profit / gross_loss if gross_loss > 0 else (float("inf") if gross_profit > 0 else float("nan"))
    net_r = (trades["net_pnl_per_unit"] / trades["initial_risk"]) if closed else pd.Series(dtype=float)
    notional_returns = (trades["net_pnl_per_unit"] / trades["entry_price"]) if closed else pd.Series(dtype=float)

    # Re-run identical signals with the frozen stress slippage assumption (5bp
    # per side); fees remain 5bp per side. Funding remains deliberately excluded.
    stressed = simulate_execution(scored, slippage_per_side=0.0005)
    stress_returns = (stressed["net_pnl_per_unit"] / stressed["entry_price"]) if len(stressed) else pd.Series(dtype=float)
    stress_total_return = float((1.0 + stress_returns).prod() - 1.0) if len(stress_returns) else 0.0
    base_total_return = float((1.0 + notional_returns).prod() - 1.0) if len(notional_returns) else 0.0

    return {
        "instrument": instrument,
        "bars_5m": len(scored),
        "long_signals": longs,
        "short_signals": shorts,
        "closed_trades": closed,
        "wins_before_funding": wins_before_funding,
        "win_rate_before_funding": wins_before_funding / closed if closed else float("nan"),
        "profit_factor_before_funding": profit_factor_before_funding,
        "average_net_r_before_funding": float(net_r.mean()) if closed else float("nan"),
        "median_net_r_before_funding": float(net_r.median()) if closed else float("nan"),
        "base_compounded_trade_return_before_funding": base_total_return,
        "stress_compounded_trade_return_before_funding": stress_total_return,
        "stress_closed_trades": len(stressed),
        "open_position": bool(open_position),
        "pending_entry": bool(pending_entry),
        "funding_settlements_covered": covered,
        "funding_settlements_expected": expected,
        "funding_coverage": coverage,
        "trade_ledger": trades,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default=START_DEFAULT, help="UTC evaluation start inclusive")
    parser.add_argument("--end", default=END_DEFAULT, help="UTC evaluation end exclusive")
    parser.add_argument("--warmup-days", type=int, default=60)
    parser.add_argument("--assets", nargs="+", choices=sorted(ASSETS), default=list(ASSETS))
    args = parser.parse_args()
    start = pd.Timestamp(args.start)
    end = pd.Timestamp(args.end)
    start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
    end = end.tz_localize("UTC") if end.tzinfo is None else end.tz_convert("UTC")
    if start >= end or args.warmup_days <= 0:
        parser.error("require start < end and warmup-days > 0")

    results = []
    failures = []
    for instrument in args.assets:
        try:
            result = audit_asset(instrument, ASSETS[instrument], start, end, args.warmup_days)
            results.append(result)
            cov = result["funding_coverage"]
            cov_text = "n/a" if pd.isna(cov) else f"{cov:.1%}"
            print(
                f"{instrument:16s} bars={result['bars_5m']:6d} "
                f"signals(L/S)={result['long_signals']}/{result['short_signals']} "
                f"closed={result['closed_trades']:4d} "
                f"wins={result['wins_before_funding']:3d} "
                f"PF={result['profit_factor_before_funding']:.2f} "
                f"avgR={result['average_net_r_before_funding']:.2f} "
                f"base={result['base_compounded_trade_return_before_funding']:.1%} "
                f"stress={result['stress_compounded_trade_return_before_funding']:.1%}"
                f"(n={result['stress_closed_trades']}) "
                f"open={int(result['open_position'])} pending={int(result['pending_entry'])} "
                f"funding={result['funding_settlements_covered']}/"
                f"{result['funding_settlements_expected']} ({cov_text})"
            )
        except Exception as exc:
            failures.append((instrument, str(exc)))
            print(f"{instrument}: FAILED: {exc}", file=sys.stderr)

    print()
    print("INTEGRATION AUDIT ONLY — not a portfolio backtest or a fully net return.")
    print("Base/stress figures compound sequential trade returns at 100% notional, 1x, one position at a time.")
    print("Base costs: 5bp fee + 2bp slippage per side; stress: 5bp fee + 5bp slippage per side.")
    print("Funding is not charged; figures are screening diagnostics, not fully net portfolio returns.")
    print("No intratrade marked-to-market equity curve or liquidation model is included.")
    if failures:
        print(f"FAILED: {len(failures)} asset(s) could not be audited.", file=sys.stderr)
        return 1
    print(f"PASSED: {len(results)} asset(s) completed signal-to-execution integration.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
