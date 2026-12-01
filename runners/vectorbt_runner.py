#!/usr/bin/env python3
"""Cross-check runner: replays the SAME execution plan through VectorBT.

Differences from quant_lab by design: VectorBT does not model funding (reported as not_modeled), exposure > 1
(leverage) is not supported, and neither fixed-MMR liquidation proxy (traded-OHLC or mark-trigger) is implemented. Everything else (fills, costs, flat windows, final close)
comes from the shared plan, so any disagreement is a real discrepancy.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from strategy_engine import (DATA_DIR, TF_MINUTES, TRADE_COLS, file_sha256, load_config, prepare,  # noqa: E402
                             run_info, save_outputs, summarize)

ENGINE = "vectorbt"


def run(cfg, output_root=None, data_dir=DATA_DIR, write=True, config_sha256=None):
    import vectorbt as vbt

    if cfg["risk"]["margin_model"] != "none":
        raise NotImplementedError("vectorbt cross-check does not model fixed-MMR liquidation proxies or mark-price triggers")
    if cfg["costs"]["funding"]["mode"] == "cached_required":
        raise NotImplementedError("vectorbt cannot satisfy cached_required funding coverage; use the quant_lab runner")
    expo = cfg["risk"]["equity_fraction"] * cfg["execution"]["leverage"]
    if expo > 1:
        raise NotImplementedError("vectorbt cross-check supports equity_fraction * leverage <= 1")
    plan, _ = prepare(cfg, data_dir)
    minutes = TF_MINUTES[cfg["data"]["timeframe"]]
    bar = pd.Timedelta(minutes=minutes)
    n = len(plan)
    bidx = plan.index.append(pd.DatetimeIndex([plan.index[-1] + bar]))
    price = pd.Series(np.append(plan["open"].to_numpy(float), plan["close"].iloc[-1]), index=bidx)
    pos = np.append(plan["exec_pos"].to_numpy(int), 0)      # final row: flat -> closes anything still open
    prev = np.r_[0, pos[:-1]]
    sig = lambda m: pd.Series(m, index=bidx)  # noqa: E731
    kwargs = dict(init_cash=cfg["risk"]["initial_equity"], fees=cfg["costs"]["fee_per_side"],
                  slippage=cfg["costs"]["slippage_per_side"], freq=f"{minutes}min", upon_opposite_entry="reverse")
    if expo < 1:
        kwargs.update(size=expo, size_type="valuepercent")
    pf = vbt.Portfolio.from_signals(
        price, sig((pos == 1) & (prev != 1)), sig((pos == 0) & (prev == 1)),
        short_entries=sig((pos == -1) & (prev != -1)), short_exits=sig((pos == 0) & (prev == -1)), **kwargs)
    # A direct long<->short flip is sent as the opposite ENTRY only and reversed by VectorBT; exits are sent
    # only for moves to flat (an exit plus an opposite entry on one bar made VectorBT drop the re-entry).

    rec = pf.trades.records_readable
    exit_bar = bidx.get_indexer(pd.DatetimeIndex(pd.to_datetime(rec["Exit Timestamp"])))
    flat_b = np.append(plan["flat_window"].to_numpy(bool), False)
    exit_reasons = np.where(exit_bar == n, "end_of_data", np.where(flat_b[exit_bar], "flat_window", "signal"))
    trades = pd.DataFrame({
        "entry_time": pd.to_datetime(rec["Entry Timestamp"]).map(lambda t: t.isoformat()),
        "exit_time": pd.to_datetime(rec["Exit Timestamp"]).map(lambda t: t.isoformat()),
        "side": rec["Direction"].str.lower(),
        "entry_price": rec["Avg Entry Price"], "exit_price": rec["Avg Exit Price"],
        "notional": rec["Size"] * rec["Avg Entry Price"],
        "fees": rec["Entry Fees"] + rec["Exit Fees"], "funding": 0.0,
        "pnl": rec["PnL"], "return": rec["Return"],
        "bars_held": ((pd.to_datetime(rec["Exit Timestamp"]) - pd.to_datetime(rec["Entry Timestamp"])) / bar).round().astype(int),
        "exit_reason": exit_reasons,
    }).reindex(columns=TRADE_COLS)
    eq = pf.value().to_numpy(float)
    metrics = summarize(cfg, bidx, price.to_numpy(float), eq, pos, trades)
    metrics.update(engine=ENGINE, funding_modeled=False, run_info=dict(run_info(cfg, data_dir), vectorbt=vbt.__version__), funding_mode="not_modeled", funding_coverage=None,
                   engine_assumptions="VectorBT from_signals replaying the shared execution plan; funding not modeled")
    if config_sha256:
        metrics["config_sha256"] = config_sha256
    equity = pd.DataFrame({"timestamp": [t.isoformat() for t in bidx], "equity": eq, "position": pos})
    if write:
        root = Path(output_root) if output_root else Path(__file__).resolve().parents[1] / "results"
        save_outputs(root / cfg["strategy_id"] / ENGINE, metrics, trades, equity)
    return metrics, trades, equity


def main():
    p = argparse.ArgumentParser(description="Run a YAML strategy through VectorBT (cross-check)")
    p.add_argument("--strategy", required=True)
    p.add_argument("--output-root", default=None)
    a = p.parse_args()
    cfg = load_config(a.strategy)
    metrics, _, _ = run(cfg, a.output_root, config_sha256=file_sha256(a.strategy))
    print(metrics)


if __name__ == "__main__":
    main()
