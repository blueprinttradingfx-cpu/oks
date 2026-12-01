#!/usr/bin/env python3
"""Exploratory sweep of the turnover controls. Selection uses the in-sample block ONLY; the out-of-sample
block is reported for the selected config and the baseline. 25 trials on one instrument/year: treat any
winner as a hypothesis, not a result. Not covered by the test suite."""
import copy
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import strategy_engine as E  # noqa: E402

HOLDS = [0, 4, 8, 16, 32]                    # bars (15m): 0, 1h, 2h, 4h, 8h
BANDS = [0.0, 0.0005, 0.001, 0.002, 0.003]   # EMA20/EMA50 gap needed to enter


def main(strategy="strategies/ema_trend_15m_1h.yaml"):
    base = E.load_config(strategy)
    df, htf = E.load_data(base)
    fund = E.load_funding(base)
    mark = (E.load_mark_data(base, expected_index=df.index)
            if base["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    margin_spec = (E.load_margin_spec(base) if base["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)

    def run(hold, band, **costs):
        c = copy.deepcopy(base)
        c["signals"]["min_hold_bars"], c["signals"]["entry_band"] = hold, band
        c["costs"].update(costs)
        plan = E.build_positions(E.build_signals(df, htf, c), c, funding=fund)
        return E.simulate(plan, c, fund, mark=mark, margin_spec=margin_spec)[0]

    rows = []
    for hold, band in itertools.product(HOLDS, BANDS):
        m = run(hold, band)
        g = run(hold, band, fee_per_side=0.0, slippage_per_side=0.0)
        rows.append(dict(hold=hold, band=band, trades=m["trades"], full=m["net_return"], gross=g["net_return"],
                         is_ret=m["in_sample"]["net_return"], is_sh=m["in_sample"]["sharpe"],
                         oos_ret=m["out_of_sample"]["net_return"], oos_sh=m["out_of_sample"]["sharpe"],
                         mdd=m["max_drawdown"]))
    print(f"{'hold':>4} {'band':>7} {'trades':>6} {'full%':>7} {'gross%':>7} {'IS%':>7} {'ISsh':>6} {'OOS%':>7} {'OOSsh':>6} {'MDD%':>7}")
    for r in sorted(rows, key=lambda r: -r["is_sh"]):
        print(f"{r['hold']:4d} {r['band']:7.4f} {r['trades']:6d} {r['full']*100:7.1f} {r['gross']*100:7.1f} "
              f"{r['is_ret']*100:7.1f} {r['is_sh']:6.2f} {r['oos_ret']*100:7.1f} {r['oos_sh']:6.2f} {r['mdd']*100:7.1f}")
    best = max(rows, key=lambda r: r["is_sh"])
    b0 = next(r for r in rows if r["hold"] == 0 and r["band"] == 0.0)
    print(f"\nselected on in-sample Sharpe: hold={best['hold']} band={best['band']}")
    print(f"  baseline  : IS {b0['is_ret']*100:6.1f}%  OOS {b0['oos_ret']*100:6.1f}%  trades {b0['trades']}")
    print(f"  selected  : IS {best['is_ret']*100:6.1f}%  OOS {best['oos_ret']*100:6.1f}%  trades {best['trades']}")
    print("  cost sensitivity of selected (full period):")
    for label, kw in (("default 5bp+2bp", {}), ("2bp+1bp", dict(fee_per_side=0.0002, slippage_per_side=0.0001)),
                      ("5bp+5bp (stress)", dict(fee_per_side=0.0005, slippage_per_side=0.0005))):
        m = run(best["hold"], best["band"], **kw)
        print(f"    {label:18s} full {m['net_return']*100:6.1f}%  IS {m['in_sample']['net_return']*100:6.1f}%  "
              f"OOS {m['out_of_sample']['net_return']*100:6.1f}%  MDD {m['max_drawdown']*100:6.1f}%")


if __name__ == "__main__":
    main(*sys.argv[1:])
