#!/usr/bin/env python3
"""Which strategies are positive across every test we run? Pass/fail screen over strategy folders.

Tests: full-year net > 0, in-sample > 0, out-of-sample > 0, net > 0 at 2bp+1bp, net > 0 at the 5bp+5bp stress,
>= 6 of 11 months positive, and the 5m version (all bar-count parameters x3, same time horizon) net > 0.
Untested script; writes results/consistency_screen.csv."""
import copy
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import strategy_engine as E  # noqa: E402
from monthly_stability import monthly  # noqa: E402

BAR_PARAMS = {"ema_trend": ["fast_ema", "slow_ema", "min_hold_bars"],
              "donchian_breakout": ["lookback", "exit_lookback", "volume_window"],
              "mean_reversion": ["bb_window", "rsi_period"], "momentum": ["lookback", "volume_window"]}
TESTS = ["net", "in_sample", "out_of_sample", "low_cost", "stress", "months", "tf_5m"]
TYPE_TO_KEY = {"ema_trend": "ema_trend", "donchian_breakout": "donchian_breakout",
               "mean_reversion": "mean_reversion", "momentum": "momentum"}


def run(cfg, fee=None, slip=None):
    c = copy.deepcopy(cfg)
    if fee is not None:
        c["costs"]["fee_per_side"], c["costs"]["slippage_per_side"] = fee, slip
    plan, fund = E.prepare(c)
    mark = (E.load_mark_data(c, expected_index=plan.index)
            if c["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    margin_spec = E.load_margin_spec(c) if c["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None
    return E.simulate(plan, c, fund, mark=mark, margin_spec=margin_spec)[0]


def scaled_5m(cfg):
    c = copy.deepcopy(cfg)
    c["data"]["timeframe"] = "5m"
    for k in BAR_PARAMS[c["signals"]["type"]]:
        c["signals"][k] *= 3
    if c["exits"]["max_hold_bars"]:
        c["exits"]["max_hold_bars"] *= 3
    return c


def main(dirs):
    rows = []
    for d in dirs:
        for p in sorted((ROOT / d).glob("*.yaml")):
            cfg = E.load_config(p)
            m = run(cfg)
            _, mo = monthly(p)
            vals = {"net": m["net_return"], "in_sample": m["in_sample"]["net_return"],
                    "out_of_sample": m["out_of_sample"]["net_return"],
                    "low_cost": run(cfg, 0.0002, 0.0001)["net_return"], "stress": run(cfg, 0.0005, 0.0005)["net_return"],
                    "months": int((mo > 0).sum()), "tf_5m": run(scaled_5m(cfg))["net_return"]}
            ok = {t: (vals[t] >= 6 if t == "months" else vals[t] > 0) for t in TESTS}
            rows.append({"strategy": cfg["strategy_id"], **{t: vals[t] for t in TESTS}, "passed": sum(ok.values()),
                         **{f"ok_{t}": ok[t] for t in TESTS}})
    rows.sort(key=lambda r: -r["passed"])
    print(f"{'strategy':40s} {'pass':>5s} " + " ".join(f"{t[:7]:>8s}" for t in TESTS))
    for r in rows:
        cells = " ".join((f"{r[t]:>5d}/11" if t == "months" else f"{r[t]*100:+7.1f}%") + ("" if r[f"ok_{t}"] else "") for t in TESTS)
        marks = "".join("Y" if r[f"ok_{t}"] else "." for t in TESTS)
        print(f"{r['strategy']:40s} {r['passed']}/{len(TESTS)}  {marks}  " + cells)
    with open(ROOT / "results" / "consistency_screen.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1:] or ["strategies/starters_noflat", "strategies/families"])
