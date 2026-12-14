import copy

import numpy as np
import pandas as pd

from crowd_data import league_timeline as TL
from crowd_data.config import load_config

CFG = load_config()


def test_doors_show_both_outcomes_and_say_thin_when_short():
    m = pd.Series([2.0, 4.0, -1.0, -3.0, 1.0, -2.0, 3.0, -1.0, 2.0, 1.0])
    d = TL.doors(m, 8)
    assert d["n"] == 10 and d["good"]["n"] == 6 and d["bad"]["n"] == 4 and abs(d["good"]["p"] + d["bad"]["p"] - 1) < 1e-9 and d["good"]["move"] > 0 > d["bad"]["move"]
    assert TL.doors(m.head(5), 8)["thin"] is True


def test_stack_range_same_direction_is_sub_additive_and_opposites_cancel_and_nothing_is_picked():
    f = CFG["league"]["anchor"]["timeline"]["stack_factor"]
    two_bad = [{"kind": "signed", "move": -2.0}, {"kind": "signed", "move": -1.0}]
    r = TL.stack_range(two_bad, CFG)
    assert abs(r["expected"] - (-2.0 + f * -1.0)) < 1e-9 and r["worst"] == r["best"]            # one fixed outcome, sub-additive (largest + f x rest)
    mixed = TL.stack_range([{"kind": "signed", "move": -2.0}, {"kind": "signed", "move": 1.5}], CFG)
    assert abs(mixed["expected"] - (-0.5)) < 1e-9                                                 # opposite signs just add
    b = TL.stack_range([{"kind": "binary", "good": {"move": 2.0, "p": 0.6}, "bad": {"move": -3.0, "p": 0.4}}, {"kind": "signed", "move": -1.0}], CFG)
    assert b["combinations"] == 2 and b["worst"] < b["best"] and abs(b["expected"] - (0.6 * (2.0 - 1.0) + 0.4 * (-3.0 + f * -1.0))) < 0.006
    assert TL.stack_range([{"kind": "signed", "move": None}], CFG) is None


def test_type_stats_counts_cases_and_close_location_against_base(tmp_path):
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2026-01-02", periods=120)
    def bars(seed):
        c = 100 * np.cumprod(1 + np.random.default_rng(seed).normal(0, 0.01, 120))
        r2 = np.random.default_rng(seed + 50)
        return pd.DataFrame({"open": c, "high": c * (1 + r2.uniform(0, 0.02, 120)), "low": c * (1 - r2.uniform(0, 0.02, 120)), "close": c}, index=idx)
    b = {"AAA": bars(1), "SPY": bars(2)}
    tags = pd.DataFrame({"ticker": "AAA", "day0": idx[10:50], "type": "senators", "sign": -1, "timing": "before bell"})
    st = TL.type_stats(tags, b, CFG)["senators"]
    assert st["n"] == 40 and not st["thin"] and 0 <= st["p_bottom"] <= 1 and st["door_good"]["n"] + st["door_bad"]["n"] <= 40
    assert TL.type_stats(tags.head(5), b, CFG)["senators"]["thin"] is True                        # case count beside every average, thin says so
    br = TL.base_rates(b, CFG, idx[0])
    assert 0 < br["bottom_third"] < 1


def test_line_for_signed_and_binary_never_pick_a_door():
    sig = {"kind": "signed", "sign": -1.0, "date": "2026-12-14", "timing": "intraday", "label": "Warren letter", "source": "manual, not source-verified", "base_bottom": 0.31, "base_top": 0.3,
           "stats": {"n": 845, "thin": False, "mean": -0.4, "p25": -1.5, "p75": 0.8, "p_bottom": 0.36, "p_top": 0.28, "n_loc": 840}}
    assert "BAD" in TL.line_for(sig) and "n=845" in TL.line_for(sig) and "36%" in TL.line_for(sig)
    bi = {"kind": "binary", "sign": 0.0, "date": "2026-12-15", "timing": "after bell", "label": "ORCL earnings", "source": "x", "doors": {"n": 12, "thin": False, "good": {"move": 1.9, "p": 0.52, "n": 6}, "bad": {"move": -2.1, "p": 0.48, "n": 6}}, "implied": None}
    t = TL.line_for(bi, CFG)
    assert "WAIT" in t and "Both doors are shown; the call is yours" in t and "+1.9%" in t and "-2.1%" in t and "Implied move not stored" in t and "No lean" in t   # 52/48 is below the lean threshold
    lean = TL.line_for({**bi, "doors": {"n": 12, "thin": False, "good": {"move": 1.9, "p": 0.7, "n": 8}, "bad": {"move": -2.1, "p": 0.3, "n": 4}}}, CFG)
    assert "leans good (70% vs 30%)" in lean and "not a call" in lean and "-2.1%" in lean                      # a lean never hides the other door
    thin = TL.line_for({**bi, "doors": {"n": 3, "thin": True}}, CFG)
    assert "Both doors are shown" not in thin and "leans" not in thin


def test_door_shrink_moves_percentages_toward_half_and_keeps_move_sizes():
    import copy
    from crowd_data import league_timeline as TL
    d = {"n": 20, "thin": False, "good": {"move": 2.0, "p": 0.75, "n": 15}, "bad": {"move": -1.5, "p": 0.25, "n": 5}}
    off = copy.deepcopy(CFG)
    off["league"]["anchor"]["timeline"]["door_shrink"]["apply"] = False
    assert TL.shrink_doors(d, off) == d                                                       # dial off: untouched
    on = copy.deepcopy(CFG)
    on["league"]["anchor"]["timeline"]["door_shrink"] = {"apply": True, "k": 0.4}
    o = TL.shrink_doors(d, on)
    assert o["good"]["p"] == 0.6 and o["bad"]["p"] == 0.4 and o["good"]["move"] == 2.0 and o["good"]["p_raw"] == 0.75
