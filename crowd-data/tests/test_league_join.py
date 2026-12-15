import copy

import numpy as np
import pandas as pd

from crowd_data import league_join as LJ
from crowd_data import paper_models as PM
from crowd_data.config import load_config

CFG = load_config()


def _table():
    d = pd.bdate_range("2026-01-05", periods=30)
    return pd.DataFrame({"ticker": "A", "date": d, "y": np.random.default_rng(0).normal(size=30), "last_key": "None", "layer": "x", "era": "e", "iv_pct": 0.5})


def _cols():
    d = pd.bdate_range("2026-01-05", periods=30)
    c = pd.DataFrame({"ticker": "A", "date": d})
    for k in ("anchor_dose", "anchor_binary_n", "stack_dose", "stack_n", "spill_dose", "prop_dose", "prop_binary", "close_loc_proxy_lag1", "range_pos_252", "close_loc_proxy", "spill_dose_hyp", "spill_binary_n_hyp"):
        c[k] = np.linspace(0, 1, 30)
    c["tag_missing"] = 0
    for k in ("news_event_n_lag1", "news_analyst_n_lag1", "news_info_n_lag1"):
        c[k] = 1
    return c


def test_every_joined_column_is_read_and_excluded_ones_are_absent():
    t, c = _table(), _cols()
    j = LJ.join(t, c, CFG)
    feats = PM.feature_columns(j, CFG["paper_desk"]["models"])
    r = LJ.check(t, j, feats, CFG)
    assert r["NOT_READ"] == [] and set(r["added_columns"]) == set(LJ.JOINED)
    for bad in CFG["league"]["anchor"]["join_columns"]["exclude"]:
        assert bad not in j.columns and bad not in feats


def test_dial_off_changes_nothing_and_missing_is_flagged_not_guessed(tmp_path):
    t = _table()
    off = copy.deepcopy(CFG)
    off["league"]["anchor"]["join_columns"]["enabled"] = False
    assert LJ.with_columns(t, off, tmp_path).equals(t)                              # explicit off copy (the app ships ON)
    c = _cols().iloc[:10]
    j = LJ.join(t, c, CFG)
    assert j["tag_missing"].iloc[-1] == 1 and j["close_loc_proxy_lag1"].iloc[-1] != j["close_loc_proxy_lag1"].iloc[-1]   # price columns stay NaN, tag part flagged
    assert CFG["league"]["anchor"]["join_columns"]["enabled"]
