import copy

from tools.breakout_entry_walkforward import (
    apply_candidate,
    candidate_grid,
    training_score,
)


def test_candidate_grid_is_small_and_valid():
    grid = candidate_grid()
    assert len(grid) == 54
    assert all(item["exit_lookback"] <= item["lookback"] for item in grid)
    assert {item["lookback"] for item in grid} == {72, 96, 120}
    assert {item["volume_mult"] for item in grid} == {0.0, 1.2}


def test_candidate_application_does_not_mutate_benchmark():
    base = {
        "signals": {
            "lookback": 96,
            "exit_lookback": 48,
            "volume_window": 20,
            "volume_mult": 0.0,
            "higher_timeframe": {"fast_ema": 50, "slow_ema": 200},
        }
    }
    original = copy.deepcopy(base)
    candidate = candidate_grid()[0]
    changed = apply_candidate(base, candidate)
    assert base == original
    assert changed["signals"]["lookback"] == candidate["lookback"]
    assert changed["signals"]["exit_lookback"] == candidate["exit_lookback"]
    assert changed["signals"]["higher_timeframe"]["fast_ema"] == candidate["htf_fast"]


def test_training_score_rejects_loss_and_excessive_drawdown():
    assert training_score({"net_return": -0.02, "max_drawdown": -0.1, "trades": 10}) < -1e8
    assert training_score({"net_return": 0.2, "max_drawdown": -0.31, "trades": 10}) < -1e8
    assert training_score({"net_return": 0.2, "max_drawdown": -0.1, "trades": 2}) < -1e8


def test_training_score_rewards_return_per_drawdown():
    lower = training_score({"net_return": 0.1, "max_drawdown": -0.1, "trades": 10})
    higher = training_score({"net_return": 0.2, "max_drawdown": -0.1, "trades": 10})
    assert higher > lower


def test_selection_falls_back_to_fixed_benchmark_when_no_candidate_qualifies():
    from tools.breakout_entry_walkforward import select_candidate

    benchmark_spec = {"lookback": 96, "exit_lookback": 48, "htf_fast": 50,
                      "htf_slow": 200, "volume_mult": 0.0}
    benchmark = (-1.0e9, benchmark_spec, {"id": "benchmark"}, [0, 0], 
                 {"net_return": -0.02, "max_drawdown": -0.1, "trades": 8})
    other = (-1.0e9, {"lookback": 72}, {"id": "other"}, [1, 1],
             {"net_return": -0.03, "max_drawdown": -0.2, "trades": 9})
    spec, cfg, raw, metrics, score, status = select_candidate(
        [other, benchmark], benchmark_spec
    )
    assert spec == benchmark_spec
    assert cfg == {"id": "benchmark"}
    assert metrics["net_return"] == -0.02
    assert score == -1.0e9
    assert status == "benchmark_fallback_no_valid_training_candidate"


def test_selection_uses_only_eligible_training_candidates():
    from tools.breakout_entry_walkforward import select_candidate

    benchmark_spec = {"lookback": 96}
    benchmark = (0.4, benchmark_spec, {"id": "benchmark"}, [], 
                 {"net_return": 0.1, "max_drawdown": -0.2, "trades": 8})
    winner_spec = {"lookback": 120}
    winner = (0.8, winner_spec, {"id": "winner"}, [], 
              {"net_return": 0.2, "max_drawdown": -0.2, "trades": 8})
    rejected = (-1.0e9, {"lookback": 72}, {"id": "rejected"}, [],
                {"net_return": -0.1, "max_drawdown": -0.1, "trades": 8})
    spec, cfg, raw, metrics, score, status = select_candidate(
        [rejected, benchmark, winner], benchmark_spec
    )
    assert spec == winner_spec
    assert cfg == {"id": "winner"}
    assert score == 0.8
    assert status == "optimized_training_pick"
