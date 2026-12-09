from pathlib import Path

import pytest

from crowd_data.config import REPO_ROOT, data_root, load_config
from crowd_data.tickers import build_ticker_table

CFG = load_config()


def test_data_root_must_be_set():
    with pytest.raises(ValueError):
        data_root({"data_root": None})


def test_data_root_inside_repo_is_refused():
    with pytest.raises(ValueError):
        data_root({"data_root": str(REPO_ROOT / "crowd-data" / "data")})


def test_data_root_outside_repo_ok(tmp_path):
    assert data_root({"data_root": str(tmp_path)}) == tmp_path.resolve()


def test_holdout_after_training_start():
    t = CFG["training"]
    assert t["stock_history_start"] <= t["window_start"] < t["holdout_start"] <= t["holdout_end"]


def test_ticker_table():
    table, skipped = build_ticker_table(CFG)
    assert table["ticker"].is_unique
    intc = table.set_index("ticker").loc["INTC"]
    assert intc["layers"] == "L2,L5"
    assert table.set_index("ticker").loc["SMCI", "permanent_caution"]
    assert not table.set_index("ticker").loc["PLTR", "tradeable_product"]
    for etf in CFG["tickers"]["etf_base"]:
        assert etf in set(table["ticker"])
    not_us = {s.upper() for s in CFG["tickers"]["not_us_listed"]}
    assert not not_us & set(table["ticker"])
    assert len(skipped) == len(not_us)
