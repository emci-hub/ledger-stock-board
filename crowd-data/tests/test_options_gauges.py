import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.core.personality import iv_percentile_pct, iv_rank_pct, personality
from crowd_data import options_gauges as OG

CFG = load_config()
S = OG.settings(CFG)


def test_rank_and_percentile_are_different_numbers():
    """emci 2026-12-22: Rank = (IV - low) / (high - low); Percentile = share of past days with lower IV. One spike makes them far apart."""
    past = pd.Series([20.0] * 9 + [80.0])                       # nine calm days and one spike a year ago
    today = 30.0
    assert iv_rank_pct(past, today) == pytest.approx(16.7, abs=0.05)       # (30-20)/(80-20)
    assert iv_percentile_pct(past, today) == 90.0                          # 9 of 10 past days were lower
    assert iv_rank_pct(pd.Series([5.0, 5.0]), 5.0) is None                 # no range, no rank
    assert iv_rank_pct(past, 90.0) == 100.0 and iv_rank_pct(past, 10.0) == 0.0     # today outside the old range clamps to the ends


def _chain(day, iv, und=100.0):
    rows = []
    for ty in ("C", "P"):
        rows.append({"date": day, "expiry": day + pd.Timedelta(days=30), "strike": 100.0, "type": ty, "iv": iv, "underlying_close": und, "dte": 30})
    return pd.DataFrame(rows)


def _stock(n=300):
    d = pd.bdate_range(end="2026-12-18", periods=n)
    c = 100 * np.cumprod(1 + np.random.default_rng(3).normal(0, 0.01, n))
    return pd.DataFrame({"date": d, "adj_high": c * 1.01, "adj_low": c * 0.99, "adj_close": c, "close": c}), d


def test_personality_reports_true_rank_and_separate_percentile():
    st, d = _stock()
    ivs = np.r_[np.full(len(d) - 1, 0.30), 0.60]
    ivs[-60] = 0.20                                             # one low
    opts = pd.concat([_chain(day, v) for day, v in zip(d, ivs)], ignore_index=True)
    cfg = CFG
    out = personality(st, opts, d[-1], cfg)
    assert out["iv_rank_pct"] == 100.0                           # today is the year's high
    assert out["iv_percentile_pct"] == pytest.approx(100.0)
    ivs2 = np.r_[np.full(len(d) - 1, 0.30), 0.40]
    ivs2[-60], ivs2[-80] = 0.20, 0.60
    opts2 = pd.concat([_chain(day, v) for day, v in zip(d, ivs2)], ignore_index=True)
    o2 = personality(st, opts2, d[-1], cfg)
    assert o2["iv_rank_pct"] == 50.0 and o2["iv_percentile_pct"] > 95      # (0.4-0.2)/(0.6-0.2); 0.4 beats every day but one
    assert o2["iv_rank_pct"] != o2["iv_percentile_pct"]


def test_gauge_words_and_band_edges():
    from crowd_data import iv30 as IV
    I = CFG["iv30"]
    s = pd.Series(np.r_[np.linspace(0.2, 0.6, 129), 0.2 + 0.4 * 0.29], index=pd.bdate_range(end="2026-12-18", periods=130))
    g = IV.rank_gauge(s, I)
    assert g["words"] == "Cheap" and g["rank"] < 30 and g["n_days"] == 130 and g["label"] == "6m IV Rank" and g["flag"] == "full"
    assert IV.rank_words(30.0, I) == "Fair" and IV.rank_words(50.0, I) == "Fair" and IV.rank_words(50.1, I) == "Expensive" and IV.rank_words(29.9, I) == "Cheap"
    assert IV.rank_words(None, I) is None


def test_too_little_history_gives_no_number():
    from crowd_data import iv30 as IV
    g = IV.rank_gauge(pd.Series([0.3, 0.4, 0.5], index=pd.bdate_range("2026-12-14", periods=3)), CFG["iv30"])
    assert g["available"] is False and "rank" not in g and g["flag"] == "fallback" and "Only 3 days" in g["note"]


def test_wide_spread_warning_only_above_the_line():
    assert OG.spread_gauge(4.0, S)["warning"] is None
    w = OG.spread_gauge(18.4, S)
    assert w["wide"] is True and w["warning"].startswith("Wide buy/sell gap")
    assert OG.spread_gauge(S["wide_spread_pct"], S)["wide"] is False and OG.spread_gauge(None, S) == {"available": False}


def test_tfsa_labels_are_plain_and_unknown_is_unknown():
    assert OG.tfsa_tag("long_call") == OG.tfsa_tag("Long Put") == "TFSA OK: long call/put"
    assert OG.tfsa_tag("covered_call") == "Needs 100 shares" and OG.tfsa_tag("cash_secured_put") == "Needs cash for 100 shares"
    assert OG.tfsa_tag("iron_condor") == "Not allowed in TFSA" and OG.tfsa_tag("naked_put") == "Not allowed in TFSA"
    assert OG.tfsa_tag("calendar_spread") == OG.UNKNOWN_TFSA and OG.tfsa_tag(None) == OG.UNKNOWN_TFSA


def test_move_gauge_compares_priced_day_with_past_event_days_and_keeps_cpi_fomc_apart():
    d = pd.bdate_range("2023-10-02", "2026-12-18")
    r = np.random.default_rng(5).normal(0, 0.01, len(d))
    cpi = [d[300], d[330], d[360], d[390]]
    fomc = [d[310], d[340], d[370], d[400]]
    for x in cpi:
        r[d.get_loc(x)] = 0.03
    for x in fomc:
        r[d.get_loc(x)] = -0.01
    c = 100 * np.cumprod(1 + r)
    bars = pd.DataFrame({"date": d, "close": c, "adj_close": c})
    m = OG.move_gauge(bars, None, {"CPI": cpi, "FOMC": fomc}, {"atm_iv": 0.5, "asof": "2026-12-18"}, S)
    assert m["implied_1d_pct"] == pytest.approx(0.5 / np.sqrt(252) * 100, abs=0.05)
    assert m["cpi"]["n"] == 4 and m["cpi"]["typical_pct"] == pytest.approx(3.0, abs=0.2) and m["cpi"]["small"] is True
    assert m["fomc"]["typical_pct"] == pytest.approx(1.0, abs=0.2) and m["cpi"]["typical_pct"] != m["fomc"]["typical_pct"]
    assert m["earnings"]["too_few"] is True                      # no earnings dates stored: say so
    assert OG.move_gauge(bars, None, {"CPI": cpi[:2], "FOMC": []}, None, S)["implied_1d_pct"] is None   # no chain, no priced move


def test_next_anchor_is_the_next_confirmed_day_earnings_only():
    ev = [{"lands": "2027-01-15", "label": "earnings", "precision": "day"}, {"lands": "2026-12-01", "label": "earnings", "precision": "day"},
          {"lands": "2027-01-05", "label": "Earnings (date not confirmed)", "precision": "approx"}, {"lands": "2027-01-03", "label": "news: Q4 headline", "precision": "day"},
          {"lands": "2027-01-10", "label": "SEC response due", "precision": "day"}, {"lands": "2027-01-20", "label": "Q4 results", "precision": "day"}]
    assert OG.next_anchor(ev, pd.Timestamp("2026-12-22")) == pd.Timestamp("2027-01-15")
    assert OG.next_anchor([], pd.Timestamp("2026-12-22")) is None and OG.next_anchor(ev[2:3], pd.Timestamp("2026-12-22")) is None
