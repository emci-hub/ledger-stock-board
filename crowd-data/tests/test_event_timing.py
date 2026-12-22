import numpy as np
import pandas as pd

from crowd_data import event_timing as ET

D = pd.bdate_range("2023-10-02", "2026-12-18")


def bars(seed=1, jump_days=(), sigma=0.01):
    r = np.random.default_rng(seed).normal(0, sigma, len(D))
    for i, m in jump_days:
        r[i] = m
    return pd.DataFrame({"date": D, "close": 100 * np.cumprod(1 + r), "adj_close": 100 * np.cumprod(1 + r)})


def test_after_the_close_lands_the_next_session_and_before_the_open_the_same_day():
    day = D[300]
    assert ET.anchor_index(D, day, "After market close") == (301, False)
    assert ET.anchor_index(D, day, "Before market open") == (300, False)
    assert ET.anchor_index(D, day, None) == (301, True)          # unknown timing is treated as after the close and counted


def test_anchor_day_is_a_multiple_of_the_normal_day_and_carries_n():
    i = [400, 460, 520, 580]
    b = bars(jump_days=[(k + 1, 0.05) for k in i])                # a 5% move the session after each after-close report
    earn = pd.DataFrame({"report_date": [D[k] for k in i], "when": ["After market close"] * 4})
    ev = ET.events(b, earn)
    c = ET.card(ev)
    assert ev["n_earn"] == 4 and c["anchor"]["n"] == 4 and c["anchor"]["x"] > 3 and c["anchor"]["small"]
    assert len(c["anchor"]["last4"]) == 4 and all(x["move_pct"] > 4 for x in c["anchor"]["last4"])


def test_too_few_cases_shows_no_number():
    b = bars()
    earn = pd.DataFrame({"report_date": [D[400], D[460]], "when": ["Before market open"] * 2})
    c = ET.card(ET.events(b, earn))
    assert c["anchor"]["too_few"] and "x" not in c["anchor"]


def test_events_before_2024_and_with_incomplete_windows_are_left_out():
    b = bars()
    earn = pd.DataFrame({"report_date": [pd.Timestamp("2023-11-01"), D[-2]], "when": ["Before market open"] * 2})
    assert ET.events(b, earn)["n_earn"] == 0


def test_runup_choppy_when_the_weeks_before_are_wide_and_the_week_after_cools():
    r = np.random.default_rng(3).normal(0, 0.005, len(D))
    idx = [400 + 50 * j for j in range(8)]
    for k in idx:
        r[k - 14:k] = np.random.default_rng(k).normal(0, 0.03, 14)
    b = pd.DataFrame({"date": D, "close": 100 * np.cumprod(1 + r)})
    earn = pd.DataFrame({"report_date": [D[k] for k in idx], "when": ["Before market open"] * 8})
    c = ET.card(ET.events(b, earn))
    assert c["runup"]["10"]["words"] == "choppier than usual" and c["after_earnings"]["x"] < 1.3


def test_big_move_days_are_found_outside_earnings_windows_with_a_gap():
    b = bars(jump_days=[(300, 0.08), (302, 0.08), (500, -0.09)], sigma=0.001)
    ev = ET.events(b, pd.DataFrame({"report_date": [D[250]], "when": ["Before market open"]}))
    days = [x["date"] for x in ev["big"]]
    assert str(D[300].date()) in days and str(D[302].date()) not in days   # 300 and 302 count once (gap)
    ev2 = ET.events(b, pd.DataFrame({"report_date": [D[300]], "when": ["Before market open"]}))
    assert str(D[300].date()) not in [x["date"] for x in ev2["big"]]  # a day inside an earnings week is the earnings move, not "big news"


def test_pooled_keeps_each_stocks_own_normal_day():
    b1, b2 = bars(1), bars(2)
    earn = pd.DataFrame({"report_date": [D[400 + 60 * j] for j in range(5)], "when": ["Before market open"] * 5})
    p = ET.pooled([ET.events(b1, earn), ET.events(b2, earn)])
    assert p["anchor"]["n"] == 10 and p["normal_day_pct"] is None
