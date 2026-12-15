"""Anchor-day study: signs, timing, tape thirds, verdict logic, stacking, coverage. Thresholds come from config."""
import copy

import numpy as np
import pandas as pd

from crowd_data import league_anchor as LA
from crowd_data.config import load_config

CFG = load_config()


def _bars(n=60):
    d = pd.bdate_range("2026-01-02", periods=n)
    c = 100 + np.arange(n) * 0.1
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c + 0.9}, index=d)


def _ev(n=80, rightness=1.0, seed=1):
    rng = np.random.default_rng(seed)
    b = _bars(60)
    rows = []
    for i in range(n):
        good = i % 2 == 0
        d0 = b.index[2 + i % 50]
        right = rng.random() < rightness
        abn = (1 if good else -1) * (1 if right else -1) * 1.0
        rows.append(dict(ticker="AAA", accession=f"a{i}", tier="good" if good else "confirmed", category="X", grade=5,
                         filed=d0 - pd.Timedelta(days=1 if i % 3 == 0 else 0), day0=d0, abn0=abn, x0=abn * 2, fwd_1_5=abn, pre_drift=0.0))
    return pd.DataFrame(rows), {"AAA": b}


def test_sign_dose_and_timing():
    ev, _ = _ev(6)
    s = LA.sign_dose(ev, CFG)
    assert (s["sign"][s["tier"] == "good"] == 1).all() and (s["sign"][s["tier"] == "confirmed"] == -1).all()
    assert set(s["timing"]) == {"after bell", "before/intraday"}
    ev2 = ev.assign(tier="unknown")
    assert LA.sign_dose(ev2, CFG)["sign"].isna().all()   # unsigned is never guessed


def test_tape_close_location_and_gap():
    ev, bars = _ev(4)
    t = LA.add_tape(LA.sign_dose(ev, CFG), bars)
    assert (t["close_loc0"].dropna() > 0.9).all()     # close = low+1.9 of a 2-wide range
    assert t["gap0"].notna().all()


def test_direction_perfect_is_green_and_noise_is_not():
    cfg = copy.deepcopy(CFG)
    cfg["league"]["anchor"]["min_n"] = 20
    cfg["league"]["anchor"]["primary_start"] = "2026-01-01"
    ev, bars = _ev(200, 1.0)
    t = LA.add_tape(LA.sign_dose(ev, cfg), bars)
    r = LA.direction(t, cfg)
    assert r[(r.target == "abnormal day-0 sign") & (r.timing == "all")].iloc[0]["verdict"] == "GREEN"
    ev, bars = _ev(200, 0.5, seed=5)
    t = LA.add_tape(LA.sign_dose(ev, cfg), bars)
    r = LA.direction(t, cfg)
    assert r[(r.target == "abnormal day-0 sign") & (r.timing == "all")].iloc[0]["verdict"] != "GREEN"


def test_thin_slice_says_thin():
    ev, bars = _ev(5)
    t = LA.add_tape(LA.sign_dose(ev, CFG), bars)
    assert (LA.direction(t, CFG)["verdict"] == "THIN").all()


def test_headline_types_show_n():
    ev, bars = _ev(40)
    t = LA.add_tape(LA.sign_dose(ev, CFG), bars)
    t["day0"] = pd.to_datetime(t["day0"]) + pd.Timedelta(days=4000)  # past race_start
    r = LA.headline_types(t, CFG)
    assert (r["n"] > 0).all() and "thin" in r


def test_stacking_labels():
    ev, bars = _ev(2)
    ev.loc[:, "ticker"] = "AAA"
    ev["day0"] = pd.Timestamp("2026-03-02")
    ev["tier"] = ["good", "confirmed"]
    t = LA.add_tape(LA.sign_dose(ev, CFG), bars)
    t["x0"] = 1.0
    assert set(LA.stacking(t, CFG)["kind"]) == {"stacked mixed"}
