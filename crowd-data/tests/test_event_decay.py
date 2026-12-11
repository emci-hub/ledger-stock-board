"""Event decay curves: Day 0 placement, back-to-normal, summary (descriptive only)."""
import numpy as np
import pandas as pd
import pytest

from crowd_data import event_decay as ED
from crowd_data.config import load_config

CFG = load_config()


def test_day0_placement_by_type():
    d = pd.bdate_range("2023-01-02", periods=60)
    earn = pd.DataFrame({"report_date": [d[10], d[20], d[30]],
                         "when": ["Before market open", "After market close", None]})
    fil = pd.DataFrame({"form": ["8-K", "8-K", "NT 10-Q", "8-K"], "filed": [d[40], d[42], d[44], d[46]],
                        "accepted": pd.to_datetime([d[40] + pd.Timedelta(hours=21), d[42] + pd.Timedelta(hours=12),
                                                    d[44] + pd.Timedelta(hours=20), d[46]]).tz_localize("UTC"),
                        "items": ["5.02,9.01", "2.02,9.01", None, "8.01"]})
    macro = pd.DataFrame({"date": [d[5]], "event": ["CPI"]})
    ev = ED.events(d, earn, macro, fil, CFG).set_index("type")
    assert ev.loc["EARNINGS", "i"].tolist() == [10, 21]            # BMO same day, AMC next day, unknown skipped
    assert ev.loc["CPI", "i"] == 5
    assert ev.loc["LEADER_CHANGE", "i"] == 41                      # after the close -> next session
    assert ev.loc["LATE_FILING", "i"] == 45
    assert ev.loc["COMPANY_NEWS", "i"] == 46                       # midnight UTC = 7 pm ET the day before: known at the open
    assert "EARNINGS" in ev.index and (ev.index == "8-K").sum() == 0   # 2.02 earnings 8-K is not a news type


def test_paths_and_back_to_normal_by_hand():
    cfg = CFG
    n = 80
    d = pd.bdate_range("2023-01-02", periods=n)
    abn = np.full(n, 1.0)
    abn[40:44] = [8.0, 4.0, 2.0, 1.1]                               # hit, then fade back to normal by day 3
    iv = np.full(n, 0.3)
    iv[38:43] = [0.36, 0.39, 0.3, 0.3, 0.3]                       # IV run-up then crush
    frame = pd.DataFrame({"date": d, "abn": abn, "iv_atm": iv})
    ev = pd.DataFrame({"i": [40], "type": ["EARNINGS"], "date": [d[40]], "detail": [""]})
    p = ED.paths("ABC", frame, ev, 1.0, cfg)
    s = p.set_index("k")
    assert s.loc[0, "abs_ratio"] == 8.0 and s.loc[2, "car"] == pytest.approx(14.0)
    assert s.loc[-1, "iv_ratio"] == pytest.approx(1.3) and s.loc[0, "iv_ratio"] == pytest.approx(1.0)
    assert ED.back_to_normal(s["abs_ratio"], 1.2, 3) == 3.0
    crushed = pd.Series([0.8] * 10 + [1.0] * 5, index=range(15))
    assert ED.back_to_normal((crushed - 1).abs() + 1, 1.05, 3) == 10.0   # a crush is not "normal" until it recovers
    cfg2 = {**cfg, "driver_lab": {**cfg["driver_lab"], "decay": {**cfg["driver_lab"]["decay"], "min_events": 1}}}
    summ, curve = ED.summarize(p, cfg2)
    r = summ.iloc[0]
    assert r["events"] == 1 and r["day0_x_normal"] == 8.0 and r["days_to_normal_move"] == 3.0


def test_window_off_the_edge_is_skipped():
    d = pd.bdate_range("2023-01-02", periods=10)
    frame = pd.DataFrame({"date": d, "abn": 1.0, "iv_atm": np.nan})
    ev = pd.DataFrame({"i": [2], "type": ["CPI"], "date": [d[2]], "detail": [""]})
    assert ED.paths("X", frame, ev, 1.0, CFG).empty


def test_stacking_adds_vs_multiplies_by_hand():
    n = 200
    abn = np.zeros(n)
    rows = []
    # three single LEADER_CHANGE events moving 4x each, three single COMPANY_NEWS moving 2x each
    for i in (10, 30, 50):
        abn[i] = 4.0
        rows.append((i, "LEADER_CHANGE"))
    for i in (70, 90, 110):
        abn[i] = 2.0
        rows.append((i, "COMPANY_NEWS"))
    # a stack: news on day 130 (+2) then a leader change on day 132 (+12): total 14 vs 6 expected
    abn[130], abn[132] = 2.0, 12.0
    rows += [(130, "COMPANY_NEWS"), (132, "LEADER_CHANGE")]
    d = pd.bdate_range("2023-01-02", periods=n)
    frame = pd.DataFrame({"date": d, "abn": abn})
    ev = pd.DataFrame({"i": [r[0] for r in rows], "type": [r[1] for r in rows]})
    ev["date"] = d[ev["i"].to_numpy()]
    st = ED.stacking(ED.event_moves("ABC", frame, ev, 1.0, CFG), CFG).set_index("kind")
    s = st.loc["stack, same direction"]
    assert s["n"] == 1 and s["avg_actual_x_normal"] == 14.0 and s["avg_sum_of_singles"] == 6.0
    assert s["median_ratio"] == pytest.approx(14 / 6, abs=0.01) and s["share_more_than_sum"] == 100
    assert s["second_event_vs_alone"] == 3.0                         # 12x vs 4x for a leader change alone
    assert st.loc["single event", "n"] == 6
    combos = ED.stacking(ED.event_moves("ABC", frame, ev, 1.0, CFG), CFG).attrs["combos"]
    assert combos.iloc[0]["combo"] == "COMPANY_NEWS+LEADER_CHANGE" and combos.iloc[0]["n"] == 1


def test_measured_windows_and_chunks():
    summ = pd.DataFrame({"type": ["EARNINGS", "CPI", "LEADER_CHANGE"], "days_to_normal_move": [4.0, 0.0, np.nan]})
    curve = pd.DataFrame({"type": ["EARNINGS", "EARNINGS", "CPI"], "k": [-1, 0, -1], "abs_ratio": [0.9, 3.2, 1.5]})
    w = ED.measured_windows(summ, curve, CFG)
    assert w == {"EARNINGS": (0, 4), "CPI": (-1, 0), "LEADER_CHANGE": tuple(CFG["driver_lab"]["decay"]["chunk_fallback"])}
    d = pd.bdate_range("2023-01-02", periods=30)
    ev = pd.DataFrame({"i": [10], "type": ["EARNINGS"], "date": [d[10]], "detail": [""]})
    tags = ED.chunk_tags(d, ev, w, CFG)
    assert list(tags.index[tags["regime"] == "EVENT"]) == [10, 11, 12, 13, 14]
    ch = ED.chunks(tags)
    assert list(ch["regime"]) == ["QUIET", "EVENT", "QUIET"] and list(ch["days"]) == [10, 5, 15]


def test_severity_from_rules_known_at_the_open_and_drift_after_day0():
    d = pd.bdate_range("2023-01-02", periods=80)
    earn = pd.DataFrame({"report_date": [d[10], d[40]], "when": ["Before market open"] * 2,
                         "surprise_pct": [15.0, -3.0]})
    fil = pd.DataFrame({"form": ["8-K"], "filed": [d[25]], "items": ["4.02"],
                        "accepted": pd.to_datetime([d[25] + pd.Timedelta(hours=12)]).tz_localize("UTC")})
    ev = ED.events(d, earn, None, fil, CFG)
    sev = dict(zip(ev["type"] + ev["i"].astype(str), ev["severity"]))
    assert sev == {"EARNINGS10": 2.0, "RESTATEMENT25": -3.0, "EARNINGS40": -1.0}
    abn = np.zeros(80)
    abn[10], abn[11:16] = 5.0, 0.4                                    # big beat: +5 on day 0, then +0.4/day drift
    abn[25], abn[26:31] = -8.0, -0.5
    frame = pd.DataFrame({"date": d, "abn": abn})
    tab = ED.severity_table(ED.event_moves("ABC", frame, ev, 1.0, CFG), CFG).set_index("severity")
    assert tab.loc["+2", "day0_mean_pct"] == 5.0 and tab.loc["+2", "drift_1_5_pct"] == pytest.approx(2.0)
    assert tab.loc["-3", "drift_1_5_pct"] == pytest.approx(-2.5) and tab.loc["-3", "types"] == "RESTATEMENT"


def test_new_baseline_and_quiet_only():
    n = 120
    d = pd.bdate_range("2023-01-02", periods=n)
    abn = np.r_[np.tile([0.1, -0.1], 30), np.zeros(5), np.tile([0.4, -0.2], 27) + 0.0, np.zeros(1)][:n]
    frame = pd.DataFrame({"date": d, "abn": abn})
    ev = pd.DataFrame({"i": [60], "type": ["EARNINGS"], "date": [d[60]], "severity": [2.0], "detail": [""]})
    mv = ED.event_moves("ABC", frame, ev, 1.0, CFG)
    nb = ED.new_baseline(mv, {"EARNINGS": (0, 4)}, CFG).set_index("type")
    r = nb.loc["EARNINGS"]
    assert r["n"] == 1 and r["drift_before_pct_day"] == 0.0 and r["drift_after_pct_day"] == pytest.approx(0.1)
    assert r["vol_after_vs_before"] > 2
    rng = np.random.default_rng(0)
    ret = pd.Series(rng.normal(0, 1, 300), index=d.append(pd.bdate_range(d[-1] + pd.Timedelta(days=1), periods=180)))
    regime = pd.Series("QUIET", index=ret.index)
    ret.iloc[::10] *= 6
    regime.iloc[::10] = "EVENT"
    q = ED.quiet_only(ret, regime)
    assert q["steadier_x"] > 1.5 and q["fat_tails_quiet"] < q["fat_tails_full"]
