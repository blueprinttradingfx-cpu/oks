"""Every shipped strategy file must load under the strict schema, and ids must be unique."""
from pathlib import Path

import pytest
import strategy_engine as eng

FILES = sorted((Path(__file__).resolve().parents[1] / "strategies").rglob("*.yaml"))


def test_strategy_files_are_found():
    assert len(FILES) >= 22


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_every_strategy_file_validates(path):
    eng.load_config(path)


def test_strategy_ids_are_unique_so_results_never_overwrite_each_other():
    ids = [eng.load_config(p)["strategy_id"] for p in FILES]
    assert len(ids) == len(set(ids))
