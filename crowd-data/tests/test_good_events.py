"""Good side: frozen mapping, EPS bands, beat+raise merge, reader tone, unknown timing skipped, day types good/bad/mixed."""
import numpy as np
import pandas as pd

from crowd_data import event_objects as EO, good_events as GE
from crowd_data.config import load_config

CFG = load_config()


def test_dial_off_and_label_says_not_validated():
    assert CFG["driver_lab"]["good_events"]["enabled"] is False
    assert "not reader-validated" in GE.LABEL


def test_eps_bands_and_unknown():
    assert GE.eps_grade(3, CFG) is None and GE.eps_grade(5, CFG) == 5 and GE.eps_grade(12, CFG) == 6 and GE.eps_grade(40, CFG) == 7
    assert GE.eps_grade(float("nan"), CFG) is None and GE.eps_grade(None, CFG) is None


def test_text_hits_map_to_classes_and_best_grade_wins():
    sc = pd.DataFrame([{"accession": "a1", "filed": "2025-03-03", "accepted": None, "items": "2.02",
                        "hits": "raises guidance (+2); partnership (+1)"},
                       {"accession": "a2", "filed": "2025-03-04", "accepted": None, "items": "8.01", "hits": "restate (-3)"}])
    rows = GE.from_text(sc, CFG, "ON")
    assert len(rows) == 1 and rows[0]["category"] == "GUIDANCE_RAISE" and rows[0]["grade"] == 7 and rows[0]["tier"] == "good"


def test_earnings_beat_timing_and_unknown_timing_skipped():
    e = pd.DataFrame({"report_date": ["2025-02-05", "2025-05-05"], "when": ["after close", None], "surprise_pct": [12.0, 30.0]})
    rows = GE.from_earnings(e, CFG, "ON")
    assert len(rows) == 1 and rows[0]["grade"] == 6 and rows[0]["accepted"].hour == 22


def test_beat_and_raise_merge():
    rows = GE.from_earnings(pd.DataFrame({"report_date": ["2025-02-05"], "when": ["after close"], "surprise_pct": [12.0]}), CFG, "ON")
    rows += GE.from_text(pd.DataFrame([{"accession": "a1", "filed": "2025-02-05", "accepted": None, "items": "2.02", "hits": "raised guidance (+2)"}]), CFG, "ON")
    out = GE.merge_beat_and_raise(rows, CFG)
    assert [r["category"] for r in out] == ["BEAT_AND_RAISE"] and out[0]["grade"] == 9


def test_reader_tone_good_only_new_info():
    lab = pd.DataFrame({"accession": ["a1", "a2"], "filed": ["2025-01-02"] * 2, "tone": ["good", "good"], "new_info": [True, False],
                        "quote": ["q", "q"], "items": ["2.02"] * 2})
    assert [r["accession"] for r in GE.from_reader_tone(lab, CFG, "ON")] == ["a1"]


def test_good_pools_use_good_tier_and_day_types():
    assert EO.pool_of("BEAT_AND_RAISE", CFG) == "GOOD_RESULTS" and EO.tiers_of("GOOD_RESULTS") == ("good",)
    days = pd.bdate_range("2024-01-02", periods=40)
    rows = []
    for i, d in enumerate(days):
        rows.append({"ticker": "A", "day0": d, "era": "ai_race", "tier": "good", "fwd_1_5": 1.0 if i % 2 else -1.0, "current_version": True})
    rows.append({"ticker": "A", "day0": days[0], "era": "ai_race", "tier": "watch", "fwd_1_5": -1.0, "current_version": True})
    t = EO.day_types(pd.DataFrame(rows), CFG).set_index(["era", "day_type"])
    assert t.loc[("ai_race", "good"), "days"] == 39 and t.loc[("ai_race", "mixed"), "days"] == 1
    assert t.loc[("ai_race", "good"), "earns_odds"] and not t.loc[("ai_race", "mixed"), "earns_odds"]
    assert t.loc[("ai_race", "bad"), "days"] == 0
