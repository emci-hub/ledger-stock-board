"""Step 0 mini test: QUIET/EVENT tags use only what was known that morning; descriptive table."""
import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import mini_regime as MR
from crowd_data.config import load_config
from crowd_data.regimes import load_macro, tag

CFG = load_config()


def days(n=60, start="2023-01-02"):
    return pd.bdate_range(start, periods=n)


def test_dial_ships_off_and_macro_calendar_has_sources():
    assert MR.settings(CFG)["enabled"] is False
    m = load_macro(CFG)
    assert set(m["event"]) == {"CPI", "JOBS", "FOMC"} and m["source"].str.startswith("https://").all()
    assert pd.Timestamp("2022-06-10") in set(m[m["event"] == "CPI"]["date"])


def test_earnings_window_is_minus5_to_plus3():
    d = days()
    e = pd.DataFrame({"report_date": [d[20]], "when": ["After market close"]})
    t = tag(d, e, load_macro(CFG).iloc[:0], None, CFG)
    ev = t.index[t["regime"] == "EVENT"]
    assert list(ev) == list(range(15, 24))
    assert "EARNINGS" in t.loc[15, "reasons"] and t.loc[14, "regime"] == "QUIET"


def test_8k_counts_from_the_first_open_after_acceptance_and_filters_items():
    d = days()
    fil = pd.DataFrame({"form": ["8-K", "8-K", "8-K"], "filed": [d[10], d[30], d[40]],
                        "accepted": [d[10] + pd.Timedelta(hours=21),          # 16:00 ET: after the close
                                     d[30] + pd.Timedelta(hours=12),          # 07:00 ET: before the open
                                     d[40] + pd.Timedelta(hours=12)],
                        "items": ["5.02", "8.01,9.01", "2.02,9.01"]})       # the last one is the earnings 8-K
    fil["accepted"] = pd.to_datetime(fil["accepted"]).dt.tz_localize("UTC")
    t = tag(d, None, load_macro(CFG).iloc[:0], fil, CFG)
    assert t.loc[10, "regime"] == "QUIET" and t.loc[11, "regime"] == "EVENT"     # known next morning
    assert t.loc[30, "regime"] == "EVENT"                                         # known that morning
    assert t.loc[40:, "reasons"].str.contains("2.02").sum() == 0                  # earnings 8-K is not news
    assert t.loc[20, "regime"] == "EVENT" and t.loc[21, "regime"] == "QUIET"      # 10 sessions from day 11


def test_no_look_ahead_tags_ignore_prices_and_later_filings():
    d = days(80)
    e = pd.DataFrame({"report_date": [d[50]], "when": ["Before market open"]})
    fil = pd.DataFrame({"form": ["8-K"], "filed": [d[35]], "accepted": [pd.Timestamp(d[35]).tz_localize("UTC")
                                                                         + pd.Timedelta(hours=20)], "items": ["5.02"]})
    full = tag(d, e, load_macro(CFG), fil, CFG)
    for k in (20, 35, 44):
        cut = d[d <= d[k]]
        later_removed = fil[pd.to_datetime(fil["accepted"]) < pd.Timestamp(d[k]).tz_localize("UTC") + pd.Timedelta(hours=14)]
        morning = tag(d, e, load_macro(CFG), later_removed, CFG)
        assert morning.loc[k, "regime"] == full.loc[k, "regime"], k
        assert len(cut)                                                     # tag has no price input at all


def test_split_table_and_chart():
    cfg = copy.deepcopy(CFG)
    cfg["driver_lab"]["mini_test"].update(start="2023-01-01", end="2023-12-31")
    d = days(250)
    rng = np.random.default_rng(0)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(d))))
    stock = pd.DataFrame({"date": d, "close": close, "adj_close": close})
    day = MR.daily_frame(stock, cfg)
    e = pd.DataFrame({"report_date": [d[60], d[120], d[180]]})
    tags = tag(d, e, load_macro(cfg), None, cfg)
    rows, frame = MR.ticker_table("ABC", "ai_core", day, tags, pd.DataFrame(), None, cfg)
    by = {r["regime"]: r for r in rows}
    assert by["EVENT"]["days"] + by["QUIET"]["days"] == len(frame)
    assert np.isnan(by["QUIET"]["iv_minus_rv"])                              # no options: n/a, never 0
    assert MR.daily_frame(stock, cfg)["move_10"].iloc[0] == pytest.approx(abs(close[10] / close[0] - 1) * 100)
    svg = MR.svg_chart("ABC", frame)
    assert svg.startswith("<svg") and "<rect" in svg and "polyline" in svg


def test_earnings_gaps():
    e = pd.DataFrame({"report_date": pd.to_datetime(["2020-02-01", "2020-05-01", "2021-02-01"])})
    g = MR.earnings_gaps(e, "2020-01-01", "2021-03-01")
    assert g == ["no report between 2020-05-01 and 2021-02-01"]
