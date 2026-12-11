"""Section map: criteria are config, ratings green/yellow/red, thin never green, red when the build is missing."""
import copy

import numpy as np
import pandas as pd

from crowd_data import event_objects as EO, section_tests as ST
from crowd_data.config import load_config

CFG = load_config()


def _objs(n_good, n_bad, iv=True):
    rows = []
    for i in range(n_good + n_bad):
        rows.append({"ticker": "NVDA", "era": "ai_race", "tier": "good" if i < n_good else "confirmed", "pool": "GOOD_RESULTS" if i < n_good else "RESULTS_OUTLOOK",
                     "x0": 1.0, "iv0": 0.4 if iv else np.nan, "fwd_1_5": 1.0, "day0": pd.Timestamp("2025-01-02") + pd.Timedelta(days=i),
                     "accession": f"a{i}", "grade": 7, "current_version": True})
    return pd.DataFrame(rows)


def _tl(shaded=12, quiet=100, rate=0.05):
    seg = [{"state": "bad", "from": "x", "to": "y"}] * shaded
    return {t: {"segments": seg, "gauge": {"quiet_days": quiet, "unexplained_rate_history": rate}} for t in ("NVDA", "AMD", "SMCI")}


def _cells(green=True):
    r = {"era": "ai_race", "tier": "good", "earns_odds": True, "band_lo": 0.6 if green else 0.47, "band_hi": 0.8 if green else 0.53}
    b = {**r, "tier": "confirmed"}
    return pd.DataFrame([r, b])


def _cards(share=1.0, n=10):
    return [{"ticker": "NVDA", "explain": {"text": "x"} if i < share * n else None} for i in range(n)]


def test_all_green_and_criteria_in_config():
    assert CFG["driver_lab"]["section_tests"]["names"] == ["NVDA", "AMD", "SMCI"]
    tk = {"tickets": 40, "closed": 40, "calls_puts_closed": 35, "direction_hits": 25}
    m = ST.run(CFG, _objs(20, 20), _cells(), _tl(), tk, _cards())
    assert [x["rating"] for x in m] == ["green"] * 7


def test_thin_is_yellow_and_missing_is_red():
    m = {x["section"]: x for x in ST.run(CFG, _objs(3, 3, iv=False).iloc[:6], _cells(False), _tl(shaded=2, quiet=20, rate=0.3), None, _cards(0.8))}
    assert m[1]["rating"] == "yellow" and m[2]["rating"] == "yellow" and m[3]["rating"] == "red" and m[4]["rating"] == "yellow"
    assert m[5]["rating"] == "yellow" and m[6]["rating"] == "red" and m[7]["rating"] == "yellow"


def test_band_that_includes_50_is_never_green():
    m = {x["section"]: x for x in ST.run(CFG, _objs(20, 20), _cells(False), _tl(), {"tickets": 0, "closed": 0, "calls_puts_closed": 0, "direction_hits": 0}, _cards())}
    assert m[5]["rating"] == "yellow" and m[6]["rating"] == "yellow"


def test_no_events_is_red_and_empty_cards_red():
    m = {x["section"]: x for x in ST.run(CFG, _objs(0, 0), pd.DataFrame(columns=["era", "tier", "earns_odds"]), {}, None, [])}
    assert m[1]["rating"] == "red" and m[2]["rating"] == "red" and m[7]["rating"] == "red"


def test_shrinkage_labels_thin_cell_and_keeps_own_n():
    o = _objs(60, 6)                                    # 60 good (parent big), 6 bad in one pool (thin)
    t = EO.cells(o, CFG)
    r = t[(t["pool"] == "RESULTS_OUTLOOK") & (t["tier"] == "confirmed") & (t["era"] == "ai_race")].iloc[0]
    assert not r["earns_odds"] and r["with_outcome"] == 6 and pd.isna(r["pooled_estimate_p_up"]) or r["parent_n"] < 30
    g = t[(t["pool"] == "GOOD_RESULTS") & (t["era"] == "ai_race")].iloc[0]
    assert g["earns_odds"]
