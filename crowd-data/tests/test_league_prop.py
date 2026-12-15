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


def test_leave_one_out_peers_exclude_the_pillar_and_keep_a_real_hub_effect():
    rng = np.random.default_rng(8)
    n = 600
    d = pd.bdate_range("2023-01-02", periods=n)
    hub = rng.normal(0, 1, n)
    hub[::10] *= 7
    smh = pd.Series(0.3 * hub * 0.01 + rng.normal(0, 0.003, n), index=d)          # the sector index contains the hub
    cols = {"HUB": hub * 0.01}
    for i in range(6):
        cols[f"S{i}"] = 0.5 * hub * 0.01 + rng.normal(0, 0.01, n)
    cols["LONE"] = 0.5 * hub * 0.01 + rng.normal(0, 0.01, n)
    abn = pd.DataFrame(cols, index=d)
    layers = {"HUB": "chips", **{f"S{i}": "chips" for i in range(6)}, "LONE": "solo"}
    w = LP.pair_weights(abn, smh, ["HUB"], CFG, layers).set_index("name")
    assert w.loc["S0", "adjust_used"].startswith("layer peers ex-pillar, beta") and w.loc["S0", "adjust_used"].endswith("(5)")          # 6 chips names minus the pillar (not in its own list) minus itself
    assert w.loc["LONE", "adjust_used"].startswith("SMH fallback")                     # fewer than min_peers peers
    assert w.loc["S0", "capture_raw"] > 0 and "capture_smh" in w.columns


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


def test_corrected_math_keeps_a_hub_whose_whole_layer_reacts_but_equal_weight_erases_it():
    rng = np.random.default_rng(21)
    n = 900
    d = pd.bdate_range("2023-01-02", periods=n)
    hub = rng.normal(0, 0.01, n)
    hub[::9] *= 7                                                                  # the hub's big days
    cols = {"HUB": hub}
    for i in range(6):
        cols[f"C{i}"] = 0.6 * hub + rng.normal(0, 0.01, n)                         # every chip name follows the hub, no other common factor
    abn = pd.DataFrame(cols, index=d)
    layers = {c: "chips" for c in cols}
    new = LP.pair_weights(abn, None, ["HUB"], CFG, layers).set_index("name")
    cfg_eq = copy.deepcopy(CFG)
    cfg_eq["league"]["anchor"]["pillars"]["adjust"] = "peer_equal"
    old = LP.pair_weights(abn, None, ["HUB"], cfg_eq, layers).set_index("name")
    assert (new["weight"] > 0).sum() >= 5                                           # corrected: the hub still reaches its layer
    assert (old["weight"] > 0).sum() == 0                                           # equal-weight subtraction erased it (the chip over-subtraction)
    assert new["capture_peer_equal"].notna().all()                                   # old math still reported beside it
