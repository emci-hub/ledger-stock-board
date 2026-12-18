from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data import market_weather as MW, institution_calendar as IC, witness as W

CFG = load_config()
CAL = Path(__file__).resolve().parent.parent / "calendars"
D = pd.bdate_range("2025-01-02", periods=80)


def bars(seed, base=100.0):
    r = np.random.default_rng(seed)
    c = base * np.cumprod(1 + r.normal(0, 0.01, len(D)))
    o = np.r_[base, c[:-1]] * (1 + r.normal(0, 0.003, len(D)))
    return pd.DataFrame({"date": D, "open": o, "close": c, "split_factor": 1.0})


def test_gap_uses_prior_close_and_nulls_split_days():
    b = bars(1)
    g = MW.gaps(b, 0.4)
    assert g.iloc[5] == pytest.approx(b["open"].iloc[5] / b["close"].iloc[4] - 1)
    b2 = b.copy(); b2.loc[10:, "split_factor"] = 2.0
    assert np.isnan(MW.gaps(b2, 0.4).iloc[10])


def test_weather_is_asof_the_open_not_the_close():
    bs = {"SPY": bars(1), "QQQ": bars(2), "SMH": bars(3), "AAA": bars(4)}
    vix = pd.Series(np.linspace(15, 25, len(D)), index=D)
    w1 = MW.weather_table(bs, vix, ["AAA"], D, CFG).set_index("date")
    t = D[40]
    bs2 = {k: v.copy() for k, v in bs.items()}
    for k in bs2:                                              # change everything AT or AFTER the close of day t: the open-of-t weather cannot move
        bs2[k].loc[bs2[k]["date"] >= t, "close"] *= 1.3
    vix2 = vix.copy(); vix2.loc[vix2.index >= t] += 10
    w2 = MW.weather_table(bs2, vix2, ["AAA"], D, CFG).set_index("date")
    for c in ("spy_gap", "qqq_gap", "smh_gap", "vix_prev", "vix_chg1", "breadth_above20", "breadth_gap_up"):
        assert w1.loc[t, c] == pytest.approx(w2.loc[t, c]), c


def test_vix_is_the_prior_close_and_missing_stays_nan():
    vix = pd.Series([10.0, 20.0, 30.0], index=pd.to_datetime(["2025-01-02", "2025-01-03", "2025-01-06"]))
    idx = pd.DatetimeIndex(["2025-01-02", "2025-01-03", "2025-01-06"])
    out = MW._prior(vix, idx)
    assert np.isnan(out.iloc[0]) and out.iloc[1] == 10.0 and out.iloc[2] == 20.0
    w = MW.weather_table({"SPY": bars(1)}, None, [], D, CFG)
    assert w["vix_prev"].isna().all() and (w["wx_missing"] == 1.0).all()


def test_opex_and_quad_witching_and_month_end():
    s = pd.bdate_range("2025-01-02", "2025-12-31").difference([pd.Timestamp("2025-04-18")])   # Good Friday is not a session
    t = IC.calendar_table(s, None, CFG).set_index("date")
    assert t.loc["2025-03-21", "is_quad_witching"] == 1.0 and t.loc["2025-03-21", "is_opex"] == 1.0
    assert t.loc["2025-04-17", "is_opex"] == 1.0                      # April 18 2025 is Good Friday: the session before
    assert t.loc["2025-01-31", "is_month_end"] == 1.0 and t.loc["2025-12-31", "is_quarter_end"] == 1.0
    assert t.loc["2025-03-20", "days_to_opex"] == 1.0 and t.loc["2025-03-21", "days_to_opex"] == 0.0


def test_13f_deadline_moves_off_a_weekend():
    d = IC.thirteenf_deadlines(2025, 2025)
    assert pd.Timestamp("2025-05-15") in d and pd.Timestamp("2025-08-14") in d and all(x.weekday() < 5 for x in d)


def test_rv_percentile_uses_prior_closes_only():
    r = np.random.default_rng(5)
    c = pd.Series(100 * np.cumprod(1 + r.normal(0, 0.01, 400)), index=pd.bdate_range("2024-01-02", periods=400))
    a = IC.realized_vol_pct(c, 20, 100)
    c2 = c.copy(); c2.iloc[-1] *= 3
    b = IC.realized_vol_pct(c2, 20, 100)
    assert a.iloc[-1] == b.iloc[-1]                                  # today's own close cannot enter today's gauge


def test_unsourced_calendar_rows_feed_nothing(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("kind,date,source,retrieved\nrussell,2025-06-27,,\nrussell,2025-06-27,https://x.test,2026-12-18\n")
    assert len(IC.load_sourced(p)) == 1


def test_roster_is_locked_and_power_is_1_to_3():
    r = W.load_roster(CAL / "speakers.csv")
    assert {"C.C. Wei", "Christophe Fouquet", "Sam Altman", "Elon Musk", "Jensen Huang", "Howard Lutnick", "Donald Trump"} <= set(r["speaker"])
    assert 15 <= len(r) <= 25 and r["power_level"].isin([1, 2, 3]).all()


def test_events_need_a_source_and_a_stance_dated_before_the_event(tmp_path):
    p = tmp_path / "e.csv"
    p.write_text("speaker,event_date,event_kind,ticker,prior_stance,prior_stance_date,stance_source,source_url,retrieved,confidence_on_tape\n"
                 "A,2025-03-18,keynote,NVDA,bullish,2025-02-01,s,https://u,2026-12-18,\n"
                 "B,2025-03-18,keynote,NVDA,bullish,2025-03-18,s,https://u,2026-12-18,\n"
                 "C,2025-03-18,keynote,NVDA,bullish,2025-01-01,s,,,\n"
                 "D,2025-03-18,keynote,NVDA,none,,s,https://u,2026-12-18,\n")
    ok, why = W.load_events(p)
    assert set(ok["speaker"]) == {"A", "D"} and len(why) == 2


def test_track_record_uses_only_earlier_events_and_says_too_few():
    ev = pd.DataFrame({"speaker": ["A"] * 4, "ticker": ["NVDA"] * 4, "event_date": pd.to_datetime(["2025-01-10", "2025-02-10", "2025-03-10", "2025-04-10"])})
    mv = pd.DataFrame({"ticker": "NVDA", "event_date": ev["event_date"], "m1": [1.0, -2.0, 3.0, 99.0]})
    t = W.attach_track(ev, mv, "m1", 2)
    assert list(t["track_n"]) == [0, 1, 2, 3] and np.isnan(t["track_med"].iloc[1]) and t["too_few"].iloc[1]
    assert t["track_med"].iloc[2] == pytest.approx(-0.5)               # median of 1 and -2; the 3.0 and 99.0 of later events are not seen


def test_buckets_use_wilson_bonferroni_and_gate_direction_on_n():
    rows = pd.DataFrame({"wx_composite": [0.01] * 40, "wit_stance": [1.0] * 40, "m1": [0.02] * 38 + [-0.01] * 2, "m5": [0.01] * 40})
    out = {(b["bucket"], b["horizon"]): b for b in W.bucket_table(rows, ["m1", "m5"], 30, 0.05, 6)}
    assert out[("agree", "m1")]["n"] == 40 and out[("agree", "m1")]["direction_ok"]
    small = W.bucket_table(rows.head(10), ["m1"], 30, 0.05, 6)
    assert not [b for b in small if b["bucket"] == "agree"][0]["direction_ok"]


def test_relationship_rows_need_a_source_and_comove_uses_prior_returns_only():
    from crowd_data import relationships as R
    d, why = R.load(CAL / "relationships.csv")
    assert len(d) >= 4 and not why and set(d["status"]) <= {"documented", "documented_secondary"}
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2025-01-02", periods=200)
    m = pd.Series(rng.normal(0, 0.01, 200), index=idx)
    a = m + pd.Series(rng.normal(0, 0.01, 200), index=idx)
    b = m + pd.Series(rng.normal(0, 0.01, 200), index=idx)
    c1 = R.measured_comove(a, b, m)
    a2 = a.copy(); a2.iloc[-1] = 5.0
    c2 = R.measured_comove(a2, b, m)
    assert c1.iloc[-1] == c2.iloc[-1] and np.isnan(c1.iloc[0])


def test_stack_range_states_the_chance_of_its_own_corners():
    from crowd_data import league_timeline as TL
    ev = [{"kind": "binary", "good": {"move": 3.0, "p": 0.5}, "bad": {"move": -3.0, "p": 0.5}} for _ in range(3)]
    r = TL.stack_range(ev, CFG)
    assert r["worst_chance"] == pytest.approx(0.125) and r["best_chance"] == pytest.approx(0.125) and "corners" in r["range_note"]
    assert r["worst"] < r["p25"] <= r["p75"] < r["best"]


def test_same_earnings_from_two_lists_counts_once_and_different_days_stay_apart():
    from crowd_data import league_timeline as TL
    mk = lambda lab, lands, src, kind="binary": {"ticker": "NVDA", "lands": lands, "label": lab, "kind": kind, "source": src}
    evs = [mk("earnings", "2026-02-25", "calendar"), mk("NVDA Q4 earnings call", "2026-02-25", "manual"), mk("earnings", "2026-05-27", "calendar"),
           mk("headline: Lutnick says chip export rules will tighten", "2026-02-25", "news a", "signed"),
           mk("headline: Lutnick says chip export rules will tighten", "2026-02-25", "news b", "signed")]
    out = TL.dedupe_events(evs)
    assert len(out) == 3 and out[0].get("merged") == 2 and "manual" in out[0]["source"] and out[2].get("merged") == 2


def test_a_pillars_earnings_never_merges_with_the_names_own_earnings():
    from crowd_data import league_timeline as TL
    a = {"ticker": "AMD", "lands": "2026-02-25", "label": "earnings", "kind": "binary", "source": "calendar"}
    b = {"ticker": "AMD", "lands": "2026-02-25", "label": "NVDA earnings (pillar event)", "kind": "binary", "source": "pillar"}
    assert len(TL.dedupe_events([a, b])) == 2
