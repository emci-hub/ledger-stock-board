import numpy as np
import pandas as pd

from crowd_data import story_chains as SC
from crowd_data.config import load_config

CFG = load_config()


def test_exit_planned_vs_surprise_and_role():
    sur = "the board terminated mr. x as chief executive officer effective immediately following an investigation. the company named an interim ceo."
    pla = "mr. y will retire as chief executive officer on march 1 and the board has named a successor. he will serve as an advisor."
    cfo = "the chief financial officer resigned to pursue another opportunity, effective as of june 30."
    app = "the board appointed mr. z as chief executive officer."
    assert SC.classify_exit(sur, CFG) == {"role": "CEO", "kind": "SURPRISE"}
    assert SC.classify_exit(pla, CFG) == {"role": "CEO", "kind": "PLANNED"}
    assert SC.classify_exit(cfo, CFG)["role"] == "CFO"
    assert SC.classify_exit(app, CFG) is None                  # an appointment with no departure is not an exit


def test_departure_must_be_near_the_role_word():
    far = "chief executive officer. " + "x" * 600 + " an unrelated director will retire."
    assert SC.classify_exit(far, CFG) is None


def test_legal_ladder_steps_and_boilerplate_free_items():
    t = "the company received a subpoena from the sec and a wells notice. a civil complaint was also filed."
    assert set(SC.legal_steps(t, CFG)) == {"2_SUBPOENA", "3_REFERRAL", "4_CHARGES_OR_FILING"}
    assert "2.02" not in CFG["driver_lab"]["story_chains"]["legal_items"]


def test_transitions_counts_timing_and_thin_note():
    h = pd.DataFrame({"ticker": ["A", "A", "A", "B", "B"], "accession": list("abcde"),
                      "day0": pd.to_datetime(["2025-01-01", "2025-02-01", "2025-06-01", "2025-03-01", "2025-03-20"]),
                      "step": ["1_PROBE_OR_HEARING", "2_SUBPOENA", "4_CHARGES_OR_FILING", "1_PROBE_OR_HEARING", "2_SUBPOENA"]})
    tr = SC.transitions(h, CFG)
    s1 = tr["by_step"]["1_PROBE_OR_HEARING"]
    assert s1["n"] == 2 and s1["next"] == {"2_SUBPOENA": 2} and s1["days_median"] in (25, 31) and not s1["odds_shown"]
    assert "too few cases" in s1["note"] and tr["pairs"] == 3


def test_summary_honest_odds_and_analogs_no_future():
    n = 40
    o = pd.DataFrame({"ticker": [f"T{i % 5}" for i in range(n)], "day0": pd.bdate_range("2023-01-02", periods=n), "role": "CEO", "kind": "SURPRISE",
                      "era": "ai_race", "x0": -2.0, "fwd_1_5": [1.0] * 30 + [-1.0] * 10, "fwd_6_20": 0.5, "iv_ratio0": np.nan, "volume_x": 2.0})
    c = SC.summarize(o, ["role", "kind", "era"], CFG)[0]
    assert c["p_up"] == 0.75 and c["band"][0] > 0.5 and c["median_iv_ratio"] is None
    thin = SC.summarize(o.head(10), ["role", "kind", "era"], CFG)[0]
    assert thin["p_up"] is None and "too few cases" in thin["note"]
    ev = o.iloc[20]
    assert all(pd.Timestamp(a["day0"]) < pd.Timestamp(ev["day0"]) for a in SC.analogs(ev, o))
    assert all(a["ticker"] != ev["ticker"] for a in SC.analogs(ev, o))


def test_same_day_steps_are_not_a_transition_and_settle_alone_is_not_a_verdict():
    h = pd.DataFrame({"ticker": ["A", "A"], "accession": ["a", "b"], "day0": pd.to_datetime(["2025-01-01", "2025-01-01"]),
                      "step": ["2_SUBPOENA", "4_CHARGES_OR_FILING"]})
    assert SC.transitions(h, CFG)["pairs"] == 0
    assert "5_VERDICT_OR_SETTLEMENT" not in SC.legal_steps("amounts payable to settle trade accounts and a referral to our vendors", CFG)
    assert "5_VERDICT_OR_SETTLEMENT" in SC.legal_steps("the company entered a consent decree with the sec", CFG)
    assert "3_REFERRAL" not in SC.legal_steps("see the referral to section 4", CFG)


def test_analogs_stay_in_the_same_era():
    o = pd.DataFrame({"ticker": ["A", "B", "C"], "day0": pd.to_datetime(["2025-06-02", "2023-02-01", "2020-03-02"]), "role": "CEO", "kind": "PLANNED",
                      "era": ["ai_race", "ai_race", "pre_race"], "x0": 0.1, "fwd_1_5": 1.0})
    ev = o.iloc[0].copy()
    ev["day0"] = pd.Timestamp("2025-09-01")
    got = SC.analogs(ev, o)
    assert [a["ticker"] for a in got] == ["B"]
