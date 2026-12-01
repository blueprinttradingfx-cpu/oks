#!/usr/bin/env python3
"""Side-by-side report for a set of strategy YAMLs: headline metrics plus cost sensitivity.

Cost columns re-run the same plan with: zero costs (gross edge), 2 bp fee + 1 bp slippage, and a 5 bp + 5 bp
stress. Uses the quant_lab engine (funding as configured). Writes results/starters_report.csv."""
import copy
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

SCENARIOS = {"gross": (0.0, 0.0), "low": (0.0002, 0.0001), "stress": (0.0005, 0.0005)}


def evaluate(path):
    cfg = E.load_config(path)
    df, htf = E.load_data(cfg)
    fund = E.load_funding(cfg)
    mark = (E.load_mark_data(cfg, expected_index=df.index)
            if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    margin_spec = (E.load_margin_spec(cfg) if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
    sig = E.build_signals(df, htf, cfg)

    def run(fee=None, slip=None):
        c = copy.deepcopy(cfg)
        if fee is not None:
            c["costs"]["fee_per_side"], c["costs"]["slippage_per_side"] = fee, slip
        return E.simulate(E.build_positions(sig, c, funding=fund), c, fund, mark=mark, margin_spec=margin_spec)[0]

    m = run()
    row = {"strategy": cfg["strategy_id"], "net": m["net_return"], "maxdd": m["max_drawdown"],
           "sharpe": m["sharpe"], "sortino": m["sortino"], "pf": m["profit_factor"], "trades": m["trades"],
           "turnover_x": m["turnover_x"], "exposure": m["exposure"], "win": m["win_rate"],
           "is": m["in_sample"]["net_return"], "oos": m["out_of_sample"]["net_return"],
           "oos_sharpe": m["out_of_sample"]["sharpe"], "bh": m["buy_and_hold_return"]}
    for name, (fee, slip) in SCENARIOS.items():
        row[name] = run(fee, slip)["net_return"]
    return row


def f(x, pct=False, w=7):
    if x is None:
        return " " * (w - 3) + "n/a"
    return f"{x * 100:{w}.1f}" if pct else f"{x:{w}.2f}"


def main(dirs):
    rows = []
    for d in dirs:
        rows += [evaluate(p) for p in sorted((ROOT / d).glob("*.yaml"))]
    print(f"{'strategy':40s} {'net%':>7s} {'MDD%':>7s} {'Shrp':>6s} {'Sort':>6s} {'PF':>5s} {'trd':>5s} {'turn':>6s} "
          f"{'IS%':>7s} {'OOS%':>7s} | {'gross%':>7s} {'low%':>7s} {'stress%':>7s}")
    for r in rows:
        print(f"{r['strategy']:40s} {f(r['net'], 1)} {f(r['maxdd'], 1)} {f(r['sharpe'], w=6)} {f(r['sortino'], w=6)} "
              f"{f(r['pf'], w=5)} {r['trades']:5d} {r['turnover_x']:6.0f} {f(r['is'], 1)} {f(r['oos'], 1)} | "
              f"{f(r['gross'], 1)} {f(r['low'], 1)} {f(r['stress'], 1)}")
    out = ROOT / "results" / "starters_report.csv"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nbuy&hold over the same period: {rows[0]['bh'] * 100:.1f}%   wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["strategies/starters", "strategies/starters_noflat"])
