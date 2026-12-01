#!/usr/bin/env python3
"""Reference runner: the engine's own marked-to-market simulator (models funding)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from strategy_engine import (DATA_DIR, file_sha256, load_config, load_margin_spec, load_mark_data, prepare, run_info,  # noqa: E402
                             save_outputs, simulate)

ENGINE = "quant_lab"


def run(cfg, output_root=None, data_dir=DATA_DIR, write=True, config_sha256=None):
    plan, funding = prepare(cfg, data_dir)
    mark = (load_mark_data(cfg, data_dir, expected_index=plan.index)
            if cfg["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
    margin_spec = (load_margin_spec(cfg, data_dir)
                   if cfg["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
    metrics, trades, equity = simulate(plan, cfg, funding, mark=mark, margin_spec=margin_spec)
    metrics["engine"] = ENGINE
    metrics["funding_modeled"] = cfg["costs"]["funding"]["mode"] != "none"
    metrics["run_info"] = run_info(cfg, data_dir)
    if config_sha256:
        metrics["config_sha256"] = config_sha256
    if write:
        root = Path(output_root) if output_root else Path(__file__).resolve().parents[1] / "results"
        save_outputs(root / cfg["strategy_id"] / ENGINE, metrics, trades, equity)
    return metrics, trades, equity


def main():
    p = argparse.ArgumentParser(description="Run a YAML strategy with the built-in marked-to-market simulator")
    p.add_argument("--strategy", required=True)
    p.add_argument("--output-root", default=None)
    a = p.parse_args()
    cfg = load_config(a.strategy)
    metrics, _, _ = run(cfg, a.output_root, config_sha256=file_sha256(a.strategy))
    print(metrics)


if __name__ == "__main__":
    main()
