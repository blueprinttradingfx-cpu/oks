#!/usr/bin/env python3
"""Plan matrix for the EMA-trend family: {15m, 5m} x {with, without 1h bias}, flat window off, default costs.

5m runs scale the EMA spans x3 so the time horizon matches the 15m authoring (a 5m bar is a third as long).
Writes results/trend_matrix.csv."""
import copy
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402


def main():
    rows = []
    for path in sorted((ROOT / "strategies" / "starters_noflat").glob("*.yaml")):
        base = E.load_config(path)
        name = path.stem.replace("ema_trend_15m_1h_", "")
        for tf, scale in (("15m", 1), ("5m", 3)):
            for bias in (True, False):
                c = copy.deepcopy(base)
                c["data"]["timeframe"] = tf
                c["signals"]["fast_ema"] *= scale
                c["signals"]["slow_ema"] *= scale
                c["signals"]["higher_timeframe"]["require_alignment"] = bias
                df, htf = E.load_data(c)
                fund = E.load_funding(c)
                plan = E.build_positions(E.build_signals(df, htf, c), c, funding=fund)
                mark = (E.load_mark_data(c, expected_index=plan.index)
                        if c["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
                margin_spec = (E.load_margin_spec(c) if c["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
                m = E.simulate(plan, c, fund, mark=mark, margin_spec=margin_spec)[0]
                z = copy.deepcopy(c)
                z["costs"]["fee_per_side"] = z["costs"]["slippage_per_side"] = 0.0
                g = E.simulate(plan, z, fund, mark=mark, margin_spec=margin_spec)[0]
                rows.append(dict(strategy=name, tf=tf, bias1h=bias, net=m["net_return"], maxdd=m["max_drawdown"],
                                 sharpe=m["sharpe"], sortino=m["sortino"], pf=m["profit_factor"], trades=m["trades"],
                                 turnover_x=m["turnover_x"], oos=m["out_of_sample"]["net_return"], gross=g["net_return"]))
    print(f"{'strategy':13s} {'tf':>3s} {'1h bias':>7s} {'net%':>7s} {'MDD%':>7s} {'Shrp':>6s} {'PF':>5s} {'trd':>5s} {'OOS%':>6s} {'gross%':>7s}")
    for r in rows:
        print(f"{r['strategy']:13s} {r['tf']:>3s} {str(r['bias1h']):>7s} {r['net']*100:7.1f} {r['maxdd']*100:7.1f} "
              f"{(r['sharpe'] if r['sharpe'] is not None else float('nan')):6.2f} {(r['pf'] or 0):5.2f} {r['trades']:5d} "
              f"{r['oos']*100:6.1f} {r['gross']*100:7.1f}")
    out = ROOT / "results" / "trend_matrix.csv"
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
