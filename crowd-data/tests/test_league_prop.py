import copy

import numpy as np
import pandas as pd

from crowd_data import league_prop as LP
from crowd_data.config import load_config

CFG = load_config()


def _abn(seed=4, n=500):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range("2023-01-02", periods=n)
    hub = rng.normal(0, 1, n)
    hub[::12] *= 7
    smh = rng.normal(0, 1, n) * 0.01
    df = pd.DataFrame({"HUB": hub * 0.01 + smh, "FOLLOW": 0.7 * hub * 0.01 + rng.normal(0, 1, n) * 0.01 + smh, "SECTOR": smh * 3 + rng.normal(0, 1, n) * 0.002,
                       "NOISE": rng.normal(0, 1, n) * 0.01}, index=d)
    return df, pd.Series(smh, index=d)


def test_weight_survives_only_for_real_drag_not_sector_comove():
    abn, smh = _abn()
    cfg = copy.deepcopy(CFG)
    w = LP.pair_weights(abn, smh, ["HUB"], cfg).set_index("name")
    assert w.loc["FOLLOW", "weight"] > 0 and w.loc["FOLLOW", "flag"].startswith("measured")
    assert w.loc["NOISE", "weight"] == 0.0 and "no measurable" in w.loc["NOISE", "flag"]     # nothing is guessed


def test_propagate_signed_and_binary_with_timing():
    w = pd.DataFrame({"pillar": ["P", "P"], "name": ["B", "C"], "n": [20, 20], "capture_raw": [1, 1], "capture_sector": [0.8, -0.4], "weight": [0.8, -0.4], "flag": ["m", "m"]})
    bars = {"B": None, "C": None}
    a = pd.DataFrame({"ticker": ["P"], "day0": [pd.Timestamp("2026-03-03")], "sign": [-1.0], "dose": [0.5]})
    p = LP.propagate(a, w, bars).set_index("ticker")
    assert abs(p.loc["B", "prop_dose"] + 0.4) < 1e-9 and abs(p.loc["C", "prop_dose"] - 0.2) < 1e-9 and p.loc["B", "day0"] == pd.Timestamp("2026-03-03")
    b = LP.propagate(a.assign(sign=0.0), w, bars).set_index("ticker")
    assert b["prop_dose"].eq(0).all() and abs(b.loc["B", "prop_binary"] - 0.8) < 1e-9 and abs(b.loc["C", "prop_binary"] - 0.4) < 1e-9


def test_after_bell_manual_anchor_lands_next_session_and_tonight_table_flags_missing():
    cfg = copy.deepcopy(CFG)
    cfg["league"]["anchor"]["pillars"]["manual_anchors"] = [{"ticker": "P", "date": "2026-12-14", "timing": "after bell", "sign": 0, "note": "x"}]
    idx = pd.bdate_range("2026-12-01", "2026-12-31")
    bars = {"P": pd.DataFrame({"close": 1.0}, index=idx)}
    m = LP.manual_anchor_rows(cfg, bars)
    assert m.iloc[0]["day0"] == pd.Timestamp("2026-12-15")
    w = pd.DataFrame({"pillar": ["P"], "name": ["B"], "n": [20], "capture_raw": [1.0], "capture_sector": [0.5], "weight": [0.5], "flag": ["measured, sector-adjusted"]})
    t = LP.tonight_table(w, m, ["P", "B", "Z"]).set_index("name")
    assert t.loc["B", "binary_flag"] == 0.5 and t.loc["Z", "why"].startswith("no measured weight")
