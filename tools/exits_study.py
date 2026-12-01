#!/usr/bin/env python3
"""Exploratory: does an ATR stop / trailing stop help the profitable trend-style strategies?

ATR period 96 (one day of 15m bars) so the multiples are in 'daily range' units, not 15m noise. 6 variants x 3
strategies = 18 trials, one year: look at whether the direction of the effect is consistent across strategies and
across the in-sample / out-of-sample blocks, not at the single best number. Untested script."""
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import strategy_engine as E  # noqa: E402

TARGETS = {"ema_conservative": "strategies/starters_noflat/ema_trend_15m_1h_conservative.yaml",
           "breakout_slow": "strategies/families/breakout_slow.yaml",
           "breakout_conservative": "strategies/families/breakout_conservative.yaml"}
VARIANTS = [("no exits", {}), ("stop 3 ATR", {"stop_atr": 3.0}), ("stop 6 ATR", {"stop_atr": 6.0}),
            ("trail 4 ATR", {"trail_atr": 4.0}), ("trail 8 ATR", {"trail_atr": 8.0}),
            ("stop 6 + trail 8", {"stop_atr": 6.0, "trail_atr": 8.0})]


def main():
    for name, path in TARGETS.items():
        base = E.load_config(ROOT / path)
        df, htf = E.load_data(base)
        fund = E.load_funding(base)
        mark = (E.load_mark_data(base, expected_index=df.index)
                if base["risk"]["margin_model"] in {"fixed_mmr_mark_candle_proxy", "okx_isolated_tiered_mark_proxy"} else None)
        margin_spec = (E.load_margin_spec(base)
                       if base["risk"]["margin_model"] == "okx_isolated_tiered_mark_proxy" else None)
        print(f"\n{name}")
        print(f"  {'variant':18s} {'net%':>7s} {'MDD%':>7s} {'Shrp':>6s} {'trd':>4s} {'IS%':>7s} {'OOS%':>7s} {'stress%':>8s} {'avgbars':>7s}")
        for label, ex in VARIANTS:
            c = copy.deepcopy(base)
            c["exits"].update(atr_period=96, **ex)
            plan = E.build_positions(E.build_signals(df, htf, c), c, funding=fund)
            m = E.simulate(plan, c, fund, mark=mark, margin_spec=margin_spec)[0]
            s = copy.deepcopy(c)
            s["costs"]["fee_per_side"] = s["costs"]["slippage_per_side"] = 0.0005
            st = E.simulate(plan, s, fund, mark=mark, margin_spec=margin_spec)[0]
            print(f"  {label:18s} {m['net_return']*100:7.1f} {m['max_drawdown']*100:7.1f} {m['sharpe']:6.2f} {m['trades']:4d} "
                  f"{m['in_sample']['net_return']*100:7.1f} {m['out_of_sample']['net_return']*100:7.1f} "
                  f"{st['net_return']*100:8.1f} {m['avg_bars_held']:7.1f}")


if __name__ == "__main__":
    main()
