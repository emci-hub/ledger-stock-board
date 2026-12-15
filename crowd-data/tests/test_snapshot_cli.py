"""Snapshot CLI: only inside market hours (a pre-open snapshot is mostly zero bids and, once logged, blocks the good one that day), optional separate ledger file."""
from __future__ import annotations

from datetime import datetime, timezone

import snapshot_chain as SC
from crowd_data.config import load_config

CFG = load_config()


def _utc(y, m, d, h, mi):
    return datetime(y, m, d, h, mi, tzinfo=timezone.utc)


def test_pre_open_run_is_outside_the_window_and_mid_session_is_inside_winter_and_summer():
    assert not SC.in_market_window(_utc(2026, 12, 14, 14, 15), CFG)      # 9:15 ET: the run that caught only zero bids
    assert SC.in_market_window(_utc(2026, 12, 14, 18, 30), CFG)          # 13:30 ET
    assert SC.in_market_window(_utc(2026, 12, 14, 19, 30), CFG)          # 14:30 ET
    assert not SC.in_market_window(_utc(2026, 12, 14, 21, 30), CFG)      # 16:30 ET, after the close
    assert not SC.in_market_window(_utc(2026, 7, 14, 13, 15), CFG)       # 9:15 ET in summer (EDT)
    assert SC.in_market_window(_utc(2026, 7, 14, 17, 30), CFG)           # 13:30 EDT


def test_window_hours_come_from_config_not_code():
    assert CFG["paper_desk"]["chain"]["market_window_et"]["start"] and CFG["paper_desk"]["chain"]["market_window_et"]["end"]


def test_parse_args_tickers_and_optional_ledger_file():
    assert SC.parse_args(["nvda", "AMD"]) == (["NVDA", "AMD"], None)
    assert SC.parse_args(["--ledger-file", "extra.sqlite"]) == ([], "extra.sqlite")
    assert SC.parse_args(["NVDA", "--ledger-file", "x.sqlite", "AMD"]) == (["NVDA", "AMD"], "x.sqlite")
