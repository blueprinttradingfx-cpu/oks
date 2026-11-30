#!/usr/bin/env python3
"""Run every strategy YAML through the selected engines, gate on cross-engine parity, print a summary.

* One broken strategy never hides the others: failures are collected, reported and turn the exit code to 1.
* Results are written with the configured funding model (quant_lab) / without it (vectorbt cannot model funding).
  The parity gate re-runs both engines with funding disabled so the comparison is like for like.
* ``--engines quant_lab`` runs without VectorBT (no parity gate is possible, and none is claimed).
"""
import argparse
import copy
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runners"))
from strategy_engine import file_sha256, load_config  # noqa: E402
import quant_lab_runner  # noqa: E402

EQUITY_REL_TOL = 2e-3
DD_ABS_TOL = 5e-3


def pct(x):
    return "n/a" if x is None else f"{x * 100:8.2f}%"


def _engine(name):
    if name == "vectorbt":
        try:
            import vectorbt_runner
        except ImportError as e:  # pragma: no cover - depends on environment
            raise RuntimeError("vectorbt is not installed (use --engines quant_lab to skip it)") from e
        return vectorbt_runner
    return quant_lab_runner


def main():
    p = argparse.ArgumentParser(description="Run every strategy YAML through the selected engines")
    p.add_argument("--strategy-dir", default="strategies")
    p.add_argument("--output-root", default=None)
    p.add_argument("--engines", nargs="+", choices=["quant_lab", "vectorbt"], default=["quant_lab", "vectorbt"])
    p.add_argument("--no-parity", action="store_true", help="skip the cross-engine parity gate")
    a = p.parse_args()
    both = {"quant_lab", "vectorbt"} <= set(a.engines)
    failed, summary = [], []
    for path in sorted((ROOT / a.strategy_dir).glob("*.yaml")):
        try:
            cfg, sha = load_config(path), file_sha256(path)
            res = {e: _engine(e).run(cfg, a.output_root, config_sha256=sha)[0] for e in a.engines}
            q = res.get("quant_lab") or next(iter(res.values()))
            print(f"\n== {cfg['strategy_id']}  ({q['start'][:10]} -> {q['end'][:10]}, funding={q['funding_mode']}, "
                  f"coverage={pct(q['funding_coverage'])})")
            for e, m in res.items():
                note = "" if m["funding_modeled"] else "  (funding not modeled)"
                print(f"   {e:10s} ret {pct(m['net_return'])}  maxDD {pct(m['max_drawdown'])}  trades {m['trades']:4d}"
                      f"  fees ${m['total_fees']:.0f}{note}")
            for tag in ("in_sample", "out_of_sample"):
                b = q[tag]
                if b:
                    print(f"   {tag:13s} ret {pct(b['net_return'])}  maxDD {pct(b['max_drawdown'])}  "
                          f"sharpe {b['sharpe']}  B&H {pct(b['buy_and_hold_return'])}")
            summary.append((cfg["strategy_id"], q))
            if both and not a.no_parity:
                nf = copy.deepcopy(cfg)
                nf["costs"]["funding"]["mode"] = "none"
                qa = quant_lab_runner.run(nf, write=False)[0]
                va = _engine("vectorbt").run(nf, write=False)[0]
                rel = abs(qa["final_equity"] - va["final_equity"]) / qa["final_equity"] if qa["final_equity"] else 0.0
                ok = (qa["trades"] == va["trades"] and rel <= EQUITY_REL_TOL
                      and abs(qa["max_drawdown"] - va["max_drawdown"]) <= DD_ABS_TOL)
                print(f"   parity (funding off): trades {qa['trades']} vs {va['trades']}, equity diff "
                      f"{rel * 100:.3f}% -> {'OK' if ok else 'MISMATCH'}")
                if not ok:
                    failed.append(f"{path.name}: parity mismatch")
        except Exception as e:  # noqa: BLE001 - isolate each strategy
            print(f"\n== {path.name}: FAILED ({type(e).__name__}: {e})", file=sys.stderr)
            if not isinstance(e, (ValueError, RuntimeError)):
                traceback.print_exc()
            failed.append(f"{path.name}: {type(e).__name__}")
    if len(summary) > 1:
        print(f"\n{'strategy':36s} {'net':>9s} {'maxDD':>9s} {'sharpe':>7s} {'trades':>6s} {'B&H':>9s} {'OOS':>9s}")
        for sid, m in summary:
            oos = m["out_of_sample"]["net_return"] if m["out_of_sample"] else None
            print(f"{sid:36s} {pct(m['net_return'])} {pct(m['max_drawdown'])} {m['sharpe'] if m['sharpe'] is not None else 'n/a':>7} "
                  f"{m['trades']:6d} {pct(m['buy_and_hold_return'])} {pct(oos)}")
    if failed:
        print("\nFAILED: " + "; ".join(failed), file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
