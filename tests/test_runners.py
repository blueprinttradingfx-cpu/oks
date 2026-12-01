"""Runner contract: both engines emit the same outputs, deterministically, with provenance, and run_all is robust."""
import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from helpers import cfg as mkcfg, write_candles
import strategy_engine as eng

pytest.importorskip("vectorbt")
import quant_lab_runner  # noqa: E402
import vectorbt_runner  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STRATEGY = ROOT / "strategies" / "ema_trend_15m_1h.yaml"


def _cfg(end="2026-03-01T00:00:00Z", flat=False, tf="15m", htf="1H"):
    c = eng.load_config(STRATEGY)
    c["data"].update(end=end, timeframe=tf, higher_timeframe=htf)
    c["costs"]["funding"] = {"mode": "none", "fallback_rate_per_8h": 0.0}
    c["execution"]["flat_before_funding"]["enabled"] = flat
    return c


@pytest.fixture(scope="module")
def pair():
    c = _cfg(end="2026-04-15T00:00:00Z", flat=True)          # flat windows on: exercises every exit reason
    return quant_lab_runner.run(c, write=False), vectorbt_runner.run(c, write=False)


def test_both_engines_label_exits_the_same_way(pair):
    """Break caught: VectorBT reported flat-window exits as 'signal' (173 mislabelled in this window)."""
    (_, tq, _), (_, tv, _) = pair
    m = tq.merge(tv, on=["entry_time", "side"], suffixes=("_q", "_v"))
    assert len(m) == len(tq) == len(tv) > 50
    assert (m["exit_reason_q"] == m["exit_reason_v"]).all()
    assert {"flat_window", "signal"} <= set(tq["exit_reason"])   # the window really exercises both


def test_both_engines_emit_the_same_schema(pair):
    """Break caught: an output column/metric present in one engine only, or in a different order."""
    (mq, tq, eq), (mv, tv, ev) = pair
    assert sorted(mq) == sorted(mv)
    assert list(tq.columns) == list(tv.columns)
    assert list(eq.columns) == list(ev.columns) and len(eq) == len(ev)
    assert (eq["timestamp"] == ev["timestamp"]).all()


def test_equity_curves_track_each_other_bar_by_bar(pair):
    """Break caught: engines agreeing at the end but diverging in between (e.g. different marks)."""
    (_, _, eq), (_, _, ev) = pair
    assert np.abs(eq["equity"].to_numpy() - ev["equity"].to_numpy()).max() / 10000.0 < 2e-3


@pytest.mark.parametrize("tf,htf", [("5m", "1H"), ("15m", "1H"), ("1H", "1H")])
def test_engines_agree_for_every_cached_timeframe(tf, htf):
    """Break caught: a timeframe-specific bug (annualisation, bar length, HTF alignment) in one engine."""
    c = _cfg(end="2026-02-15T00:00:00Z", tf=tf, htf=htf)
    a, _, _ = quant_lab_runner.run(c, write=False)
    b, _, _ = vectorbt_runner.run(c, write=False)
    assert a["trades"] == b["trades"] > 5
    assert a["final_equity"] == pytest.approx(b["final_equity"], rel=2e-3)


@pytest.mark.parametrize("runner", [quant_lab_runner, vectorbt_runner])
def test_runs_are_byte_for_byte_deterministic(runner, tmp_path):
    """Break caught: nondeterminism (timestamps, ordering, hash seeds) leaking into result files."""
    c = _cfg()
    for name in ("a", "b"):
        runner.run(c, output_root=tmp_path / name, write=True, config_sha256="x")
    for f in ("metrics.json", "trades.csv", "equity_curve.csv"):
        da = (tmp_path / "a" / c["strategy_id"] / runner.ENGINE / f).read_bytes()
        db = (tmp_path / "b" / c["strategy_id"] / runner.ENGINE / f).read_bytes()
        assert da == db


# ----------------------------------------------------------------- provenance
def _pair_dir(d, close):
    d.mkdir()
    rows = [("2027-01-01T00:00:00Z", 1, 2, 1, close, 1), ("2027-01-01T00:15:00Z", 2, 3, 2, 3, 1)]
    write_candles(d / "BTC-USDT-SWAP_15m_2027.csv.gz", rows)
    write_candles(d / "BTC-USDT-SWAP_1H_2027.csv.gz", [("2027-01-01T00:00:00Z", 1, 4, 1, 3, 1)])


def test_data_fingerprint_changes_only_for_the_file_whose_bytes_changed(tmp_path):
    """Break caught: results that cannot be tied to the exact data they were computed from."""
    c = eng.validate_config(mkcfg(data={"start": "2027-01-01T00:00:00Z", "end": "2027-01-02T00:00:00Z"}))
    _pair_dir(tmp_path / "a", 2)
    _pair_dir(tmp_path / "b", 2)
    _pair_dir(tmp_path / "c", 2.5)
    fa, fb, fc = (eng.data_fingerprint(c, tmp_path / k) for k in "abc")
    assert set(fa) == {"BTC-USDT-SWAP_15m_2027.csv.gz", "BTC-USDT-SWAP_1H_2027.csv.gz"}
    assert fa == fb
    assert fa["BTC-USDT-SWAP_15m_2027.csv.gz"] != fc["BTC-USDT-SWAP_15m_2027.csv.gz"]
    assert fa["BTC-USDT-SWAP_1H_2027.csv.gz"] == fc["BTC-USDT-SWAP_1H_2027.csv.gz"]
    f = tmp_path / "a" / "BTC-USDT-SWAP_15m_2027.csv.gz"
    assert fa["BTC-USDT-SWAP_15m_2027.csv.gz"] == hashlib.sha256(f.read_bytes()).hexdigest()


def test_funding_file_is_fingerprinted_only_when_funding_is_used(tmp_path):
    d = tmp_path / "d"
    _pair_dir(d, 2)
    (d / "BTC-USDT-SWAP_funding_2027.csv.gz").write_bytes(b"x")
    base = mkcfg(data={"start": "2027-01-01T00:00:00Z", "end": "2027-01-02T00:00:00Z"})
    off = eng.validate_config(base)
    on = eng.validate_config(mkcfg(data=base["data"], costs={"fee_per_side": 0.0, "slippage_per_side": 0.0,
                                                              "funding": {"mode": "cached_when_available",
                                                                          "fallback_rate_per_8h": 0.0}}))
    assert "BTC-USDT-SWAP_funding_2027.csv.gz" not in eng.data_fingerprint(off, d)
    assert "BTC-USDT-SWAP_funding_2027.csv.gz" in eng.data_fingerprint(on, d)


def test_metrics_record_run_provenance(pair):
    (mq, _, _), (mv, _, _) = pair
    for m in (mq, mv):
        info = m["run_info"]
        assert {"python", "pandas", "numpy", "data_sha256"} <= set(info)
        assert all(len(h) == 64 for h in info["data_sha256"].values())
    assert "vectorbt" in mv["run_info"] and "vectorbt" not in mq["run_info"]
    assert mq["run_info"]["data_sha256"] == mv["run_info"]["data_sha256"]


# -------------------------------------------------------------------- run_all
def _short_yaml(path, end="2026-02-01T00:00:00Z"):
    txt = STRATEGY.read_text().replace("end: 2026-11-27T00:00:00Z", f"end: {end}")
    path.write_text(txt)


def _run_all(strategy_dir, out, *extra):
    return subprocess.run([sys.executable, str(ROOT / "run_all.py"), "--strategy-dir", str(strategy_dir),
                           "--output-root", str(out), *extra], capture_output=True, text=True)


def test_run_all_runs_every_strategy_even_if_one_config_is_invalid(tmp_path):
    """Break caught: one bad YAML aborting the batch and hiding the other strategies' results."""
    sd = tmp_path / "s"
    sd.mkdir()
    _short_yaml(sd / "a_good.yaml")
    bad = copy.deepcopy(STRATEGY.read_text()).replace("fee_per_side:", "fee_per_sied:")
    (sd / "b_bad.yaml").write_text(bad)
    r = _run_all(sd, tmp_path / "out")
    assert r.returncode == 1
    assert "b_bad.yaml" in r.stdout + r.stderr
    assert (tmp_path / "out" / "ema_trend_15m_1h_v2" / "quant_lab" / "metrics.json").exists()


def test_run_all_engines_flag_limits_which_engines_run(tmp_path):
    """Break caught: no way to run without VectorBT installed; parity must be skipped, not faked."""
    sd = tmp_path / "s"
    sd.mkdir()
    _short_yaml(sd / "a.yaml")
    r = _run_all(sd, tmp_path / "out", "--engines", "quant_lab")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "out" / "ema_trend_15m_1h_v2" / "quant_lab" / "metrics.json").exists()
    assert not (tmp_path / "out" / "ema_trend_15m_1h_v2" / "vectorbt").exists()
    assert "parity" not in r.stdout.lower()
    json.loads((tmp_path / "out" / "ema_trend_15m_1h_v2" / "quant_lab" / "metrics.json").read_text())


@pytest.mark.parametrize("model", ["fixed_mmr_candle_proxy", "fixed_mmr_mark_candle_proxy"])
def test_vectorbt_rejects_fixed_mmr_liquidation_proxies_explicitly(model):
    c = _cfg()
    c["risk"]["margin_model"] = model
    with pytest.raises(NotImplementedError, match="does not model"):
        vectorbt_runner.run(c, write=False)



def test_vectorbt_rejects_strict_funding_coverage_requirement():
    c = _cfg()
    c["costs"]["funding"]["mode"] = "cached_required"
    with pytest.raises(NotImplementedError, match="cannot satisfy cached_required"):
        vectorbt_runner.run(c, write=False)
