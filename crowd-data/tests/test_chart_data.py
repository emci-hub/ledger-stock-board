import numpy as np
import pandas as pd

from crowd_data import chart_data as CH
from crowd_data.config import load_config

CFG = load_config()


def test_volume_x_uses_prior_sessions_only():
    d = pd.DataFrame({"date": pd.bdate_range("2024-01-01", periods=30), "adj_volume": [100.0] * 29 + [300.0]})
    v = CH.volume_x(d, 20)
    assert v.iloc[-1] == 3.0 and np.isnan(v.iloc[5])


def test_iv_percentile_needs_prior_history_and_no_lookahead():
    iv = pd.Series([0.3] * 60 + [0.5, 0.1], index=pd.bdate_range("2024-01-01", periods=62))
    p = CH.iv_percentile(iv, 60)
    assert np.isnan(p.iloc[59]) and p.iloc[60] == 1.0 and p.iloc[61] == 0.0


def test_context_missing_is_none_not_zero():
    c = CH.context_at("2024-03-01", pd.Series(dtype=float), pd.Series(dtype=float), pd.DataFrame(columns=["date", "semis_up", "market_up", "rel20"]), None)
    assert all(v is None for v in c.values())


def test_tests_red_when_nothing_built():
    rows = CH.tests(CFG, {}, [])
    assert [r["rating"] for r in rows if r["section"] == "7b"] == ["red"]
    assert any(r["rating"] == "red" and "analyst" in r["why"] for r in rows)


def test_build_marks_events_anchors_and_upcoming():
    dates = pd.bdate_range("2024-01-01", periods=60)
    day = pd.DataFrame({"date": dates, "adj_close": np.linspace(100, 110, 60)})
    tl = pd.DataFrame({"date": dates, "state": ["quiet"] * 30 + ["bad"] * 30, "good_p": 0.0, "bad_p": 0.5, "unexplained": [False] * 59 + [True]})
    card = {"ticker": "X", "day0": str(dates[40].date()), "tier": "confirmed", "grade": 8.0, "category": "GUIDANCE_CUT", "day0_move_x": -3.1}
    earn = pd.DataFrame({"report_date": [dates[10], dates[-1] + pd.Timedelta(days=20)], "surprise_pct": [5.0, np.nan]})
    vx = pd.Series([1.0] * 59 + [2.5], index=dates)
    out = CH.build("X", day, tl, [card], {("X", card["day0"], "GUIDANCE_CUT"): 7}, vx, earn, None, {}, CFG)
    assert out["state"] == "q" * 30 + "r" * 30 and out["events"][0]["ci"] == 7 and out["unexplained"] == [59]
    assert out["volume_flags"] == [59]
    assert [a["upcoming"] for a in out["anchors"]] == [False, True]


def test_pattern_table_thin_says_so_and_needs_no_future():
    dates = pd.bdate_range("2024-01-01", periods=40)
    day = pd.DataFrame({"date": dates, "abn": np.where(np.arange(40) % 7 == 0, 4.0, 1.0)})
    objs = pd.DataFrame({"ticker": "X", "pool": "P", "era": "ai_race", "i": [5, 12, 20, 38]})
    t = CH.pattern_table(objs, {"X": (day, 1.0)}, CFG, 30)
    assert t[0]["n"] == 3 and "too few cases" in t[0]["note"] and "median_x" not in t[0]
    t2 = CH.pattern_table(objs, {"X": (day, 1.0)}, CFG, 2)
    assert len(t2[0]["median_x"]) == 6
