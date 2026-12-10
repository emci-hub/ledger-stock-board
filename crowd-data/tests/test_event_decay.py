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
    cfg2 = {**cfg, "driver_lab": {**cfg["driver_lab"], "decay": {**cfg["driver_lab"]["decay"], "min_events": 1}}}
    summ, curve = ED.summarize(p, cfg2)
    r = summ.iloc[0]
    assert r["events"] == 1 and r["day0_x_normal"] == 8.0 and r["days_to_normal_move"] == 3.0


def test_window_off_the_edge_is_skipped():
    d = pd.bdate_range("2023-01-02", periods=10)
    frame = pd.DataFrame({"date": d, "abn": 1.0, "iv_atm": np.nan})
    ev = pd.DataFrame({"i": [2], "type": ["CPI"], "date": [d[2]], "detail": [""]})
    assert ED.paths("X", frame, ev, 1.0, CFG).empty
