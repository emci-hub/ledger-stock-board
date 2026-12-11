"""Event objects: Day 0 after the filing is public, x-normal move, outcomes, pooled cells, honest odds, no look-ahead."""
import copy

import numpy as np
import pandas as pd

from crowd_data import event_objects as EO
from crowd_data.config import load_config

CFG = load_config()


def _frame(n=60, seed=1):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=n), "abn": rng.normal(0, 1, n)})


def _reader(day, acc="a1", cat="GUIDANCE_CUT", tier="confirmed"):
    return pd.DataFrame([{"ticker": "ON", "accession": acc, "day0": pd.Timestamp(day), "tier": tier, "category": cat,
                          "grade": 8, "reason": "r", "label": EO.__name__}])


def test_dial_off_and_pools_frozen_in_config():
    S = CFG["driver_lab"]["event_objects"]
    assert S["enabled"] is False and S["min_n_odds"] == 30 and "RESULTS_OUTLOOK" in S["pools"]
    assert EO.pool_of("GUIDANCE_CUT", CFG) == "RESULTS_OUTLOOK" and EO.pool_of("ROUTINE", CFG) == "OTHER"


def test_day0_is_next_session_when_filed_after_close():
    f = _frame()
    fil = pd.DataFrame({"accession": ["a1"], "accepted": [pd.Timestamp("2025-02-03 22:00", tz="UTC")]})  # 17:00 ET Monday
    out = EO.build(_reader("2025-02-03"), f, 1.0, fil, CFG, "ON")
    assert out.iloc[0]["day0"] == pd.Timestamp("2025-02-04")


def test_day0_same_day_when_filed_before_open():
    f = _frame()
    fil = pd.DataFrame({"accession": ["a1"], "accepted": [pd.Timestamp("2025-02-03 12:00", tz="UTC")]})  # 07:00 ET
    assert EO.build(_reader("2025-02-03"), f, 1.0, fil, CFG, "ON").iloc[0]["day0"] == pd.Timestamp("2025-02-03")


def test_x0_and_outcomes_and_unknown_when_window_not_closed():
    f = _frame()
    fil = pd.DataFrame({"accession": ["a1"], "accepted": [pd.Timestamp("2025-02-03 12:00", tz="UTC")]})
    o = EO.build(_reader("2025-02-03"), f, 2.0, fil, CFG, "ON").iloc[0]
    i = int(o["i"])
    assert np.isclose(o["x0"], f["abn"][i] / 2.0) and np.isclose(o["fwd_1_5"], f["abn"][i + 1:i + 6].sum())
    last = f["date"].iloc[-3]
    fil2 = pd.DataFrame({"accession": ["a1"], "accepted": [pd.Timestamp(f"{last.date()} 12:00", tz="UTC")]})
    o2 = EO.build(_reader(last), f, 2.0, fil2, CFG, "ON").iloc[0]
    assert np.isnan(o2["fwd_1_5"])                       # window not closed = unknown, never zero


def test_iv_missing_is_nan_not_zero():
    f = _frame()
    o = EO.build(_reader("2025-02-03"), f, 1.0, None, CFG, "ON").iloc[0]
    assert np.isnan(o["iv_ratio0"])


def _objs(n, up_share, pool="RESULTS_OUTLOOK", tier="confirmed", era="ai_race"):
    k = int(round(n * up_share))
    return pd.DataFrame({"ticker": "ON", "accession": [f"x{i}" for i in range(n)], "tier": tier, "category": "GUIDANCE_CUT",
                         "pool": pool, "era": era, "grade": 8, "day0": pd.bdate_range("2024-01-02", periods=n),
                         "x0": -2.0, "fwd_1_5": [1.0] * k + [-1.0] * (n - k), "pre_drift": -1.0, "iv_ratio0": np.nan,
                         "label": "L"})


def test_thin_cell_says_too_few_and_no_odds():
    t = EO.cells(_objs(12, 0.5), CFG)
    r = t[(t["pool"] == "RESULTS_OUTLOOK") & (t["tier"] == "confirmed") & (t["era"] == "ai_race")].iloc[0]
    assert not r["earns_odds"] and "too few cases (n=12" in r["note"] and "p_up" not in r or pd.isna(r.get("p_up"))


def test_enough_cases_earn_odds_with_band():
    t = EO.cells(_objs(40, 0.75), CFG)
    r = t[(t["pool"] == "RESULTS_OUTLOOK") & (t["tier"] == "confirmed") & (t["era"] == "ai_race")].iloc[0]
    assert r["earns_odds"] and r["p_up"] == 0.75 and r["band_lo"] < 0.75 < r["band_hi"]


def test_similar_never_uses_the_future():
    o = _objs(40, 0.5)
    ev = o.iloc[10]
    s = EO.similar(ev, o, CFG, top=50)
    assert (pd.to_datetime(s["day0"]) + pd.Timedelta(days=10) < ev["day0"]).all() and ev["accession"] not in set(
        o.loc[o["day0"] > ev["day0"], "accession"]) & set(s.index.map(lambda i: o.loc[i, "accession"]))


def test_card_shows_odds_only_when_earned():
    o = _objs(40, 0.75)
    c = EO.card(o.iloc[35], o, EO.cells(o, CFG), CFG)
    assert c["odds"] and c["odds"]["p_up"] == 0.75
    o2 = _objs(10, 0.5)
    c2 = EO.card(o2.iloc[8], o2, EO.cells(o2, CFG), CFG)
    assert c2["odds"] is None and "too few cases" in c2["odds_note"]


def test_eras_never_pooled_together():
    o = pd.concat([_objs(20, 0.5, era="ai_race"), _objs(20, 0.5, era="pre_race").assign(accession=lambda d: "p" + d["accession"])])
    t = EO.cells(o, CFG)
    r = t[(t["pool"] == "RESULTS_OUTLOOK") & (t["tier"] == "confirmed")].set_index("era")
    assert r.loc["ai_race", "events"] == 20 and r.loc["pre_race", "events"] == 20 and not r["earns_odds"].any()


def test_era_boundary():
    assert EO.era_of("2022-11-29", CFG) == "pre_race" and EO.era_of("2022-11-30", CFG) == "ai_race"


def test_older_reader_rows_never_count_toward_odds():
    o = pd.concat([_objs(20, 0.5).assign(current_version=True),
                   _objs(20, 0.5).assign(current_version=False, accession=lambda d: "o" + d["accession"])])
    r = EO.cells(o, CFG)
    r = r[(r["pool"] == "RESULTS_OUTLOOK") & (r["tier"] == "confirmed") & (r["era"] == "ai_race")].iloc[0]
    assert r["events_current_reader"] == 20 and r["events_older_reader"] == 20 and r["with_outcome"] == 20 and not r["earns_odds"]
    cfg = copy.deepcopy(CFG)
    cfg["driver_lab"]["event_objects"]["count_older_toward_odds"] = True
    r2 = EO.cells(o, cfg)
    assert r2[(r2["pool"] == "RESULTS_OUTLOOK") & (r2["tier"] == "confirmed") & (r2["era"] == "ai_race")].iloc[0]["earns_odds"]


def test_all_thin_card_has_counts_and_median_with_n_but_no_odds():
    o = _objs(8, 0.5)
    c = EO.card(o.iloc[7], o, EO.cells(o, CFG), CFG)
    assert c["odds"] is None and c["descriptive"]["n"] == 8 and "too few cases" in c["odds_note"]


def test_pooled_estimate_ignores_older_reader_rows():
    # 20 current rows at 50% up; 20 older rows all up must not pull the pooled estimate toward 1.
    old = _objs(20, 1.0).assign(current_version=False, accession=lambda d: "o" + d["accession"])
    cur = _objs(20, 0.5).assign(current_version=True)
    other = _objs(40, 0.5, pool="OTHER").assign(current_version=True, accession=lambda d: "z" + d["accession"])
    r = EO.cells(pd.concat([cur, old, other]), CFG)
    r = r[(r["pool"] == "RESULTS_OUTLOOK") & (r["tier"] == "confirmed") & (r["era"] == "ai_race")].iloc[0]
    assert abs(r["pooled_estimate_p_up"] - 0.5) < 0.02
