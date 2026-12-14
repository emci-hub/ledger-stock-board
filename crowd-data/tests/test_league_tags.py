"""Keyword tags, timing, coverage gate, unified columns. Rules and thresholds come from config."""
import copy

import numpy as np
import pandas as pd

from crowd_data import league_tags as LT
from crowd_data.config import load_config

CFG = load_config()


def _bars(n=80, start="2026-01-02", seed=0):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range(start, periods=n)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.01, n))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c}, index=d)


def test_keyword_types_and_signs():
    r = LT.compile_rules(CFG)
    assert LT.tag_headline("Analyst downgrades NVIDIA to Neutral", r) == ["downgrade"]
    assert "lockup" in LT.tag_headline("Anthropic lock-up expires tomorrow", r)
    assert "senators" in LT.tag_headline("Warren letter to Nvidia CEO", r)
    assert LT.tag_headline("Nvidia opens new office", r) == []
    assert r["hearing"][0] == 0 and r["earnings_tonight"][0] == 0 and r["lockup"][0] == -1 and r["upgrade"][0] == 1


def test_timing_buckets_and_after_bell_rolls_to_next_session():
    b = _bars()
    mon = pd.Timestamp("2026-01-05")
    assert LT.timing_of(pd.Timestamp("2026-01-05 13:00", tz="UTC"), CFG) == "before bell"   # 08:00 ET
    assert LT.timing_of(pd.Timestamp("2026-01-05 16:00", tz="UTC"), CFG) == "intraday"      # 11:00 ET
    assert LT.timing_of(pd.Timestamp("2026-01-05 22:00", tz="UTC"), CFG) == "after bell"    # 17:00 ET
    assert LT.effective_day(pd.Timestamp("2026-01-05 16:00", tz="UTC"), b.index, CFG) == mon
    assert LT.effective_day(pd.Timestamp("2026-01-05 22:00", tz="UTC"), b.index, CFG) == pd.Timestamp("2026-01-06")
    assert LT.effective_day(pd.Timestamp("2026-01-10 16:00", tz="UTC"), b.index, CFG) == pd.Timestamp("2026-01-12")  # Saturday


def test_tag_news_counts_ticker_day_type_once():
    b = {"AAA": _bars()}
    news = pd.DataFrame({"ticker": "AAA", "time": pd.to_datetime(["2026-01-06 15:00", "2026-01-06 16:00"], utc=True),
                         "headline": ["Firm downgrades AAA", "Another downgrade of AAA"]})
    t = LT.tag_news(news, b, CFG)
    assert len(t) == 1 and t.iloc[0]["n_headlines"] == 2 and t.iloc[0]["sign"] == -1


def test_binary_tags_are_not_signed_for_direction():
    b = {"AAA": _bars(), "SPY": _bars(seed=2)}
    tags = pd.DataFrame([{"ticker": "AAA", "day0": b["AAA"].index[40], "type": "hearing", "sign": 0, "timing": "intraday", "filed": b["AAA"].index[40]}])
    ev = LT.LA.sign_dose(LT.tags_as_events(tags, b, CFG), CFG)
    assert ev["sign"].isna().all()


def test_coverage_gate_rises_when_tags_land_on_big_days(tmp_path):
    b = _bars(300, "2025-01-02")
    spy = _bars(300, "2025-01-02", seed=9)
    # make three big excess-move days inside the window
    ix = b.index[270:275]
    b.loc[ix[0]:, ["open", "high", "low", "close"]] *= 1.0
    b.iloc[272, :] = b.iloc[272, :] * 1.15
    bars = {"AAA": b, "SPY": spy}
    reader = pd.DataFrame({"ticker": [], "day0": []})
    tag = pd.DataFrame({"ticker": ["AAA"], "day0": [b.index[272]], "category": ["downgrade"]})
    cfg = copy.deepcopy(CFG)
    cfg["league"]["anchor"]["primary_start"] = "2025-10-01"
    c = LT.coverage_compare(tmp_path, reader, tag, bars, cfg, pd.Timestamp("2025-10-01"))
    assert c["big_move_days"] > 0 and c["covered_before"] == 0 and c["covered_after"] >= 1 and c["share_after"] > c["share_before"]


def test_columns_stack_cap_spill_and_proxy():
    cfg = copy.deepcopy(CFG)
    cfg["league"]["anchor"]["primary_start"] = "2026-01-01"
    cfg["driver_lab"]["graph"]["edges"] = [{"src": "AAA", "dst": "BBB", "type": "supplier", "status": "verified"},
                                           {"src": "AAA", "dst": "CCC", "type": "customer", "status": "unverified"}]
    cfg["driver_lab"]["graph"]["non_traded"] = []
    bars = {t: _bars(seed=i) for i, t in enumerate(["AAA", "BBB", "CCC"])} | {"SPY": _bars(seed=7)}
    d0 = bars["AAA"].index[30]
    items = pd.DataFrame({"ticker": ["AAA"] * 6, "day0": [d0] * 6, "sign": [-1] * 5 + [0], "dose": [1.0] * 5 + [0.5]})
    c = LT.build_columns(items, bars, cfg)
    a = c[(c.ticker == "AAA") & (c.date == d0)].iloc[0]
    assert a["anchor_dose"] == -5.0 and a["anchor_binary_n"] == 1
    cap = cfg["league"]["anchor"]["stack_cap"]
    assert -cap < a["stack_dose"] < 0 and abs(a["stack_dose"]) <= cap               # saturates, never adds linearly
    b = c[(c.ticker == "BBB") & (c.date == d0)].iloc[0]
    cc = c[(c.ticker == "CCC") & (c.date == d0)].iloc[0]
    assert b["spill_dose"] < 0 and cc["spill_dose"] == 0 and cc["spill_dose_hyp"] < 0   # unverified edge feeds only the hypothesis column
    assert c["close_loc_proxy"].dropna().between(0, 1).all()


def test_fixture_lists_missing_columns():
    cfg = copy.deepcopy(CFG)
    cfg["league"]["anchor"]["primary_start"] = "2026-01-01"
    bars = {"NVDA": _bars(), "SPY": _bars(seed=3)}
    cols = LT.build_columns(pd.DataFrame({"ticker": ["NVDA"], "day0": [bars["NVDA"].index[10]], "sign": [-1], "dose": [0.5]}), bars, cfg)
    f = LT.fixture(cols, "NVDA")
    assert any("intraday" in m for m in f["not_stored"])


def test_post_targets_one_row_per_day_and_after_publication_span():
    b = {"AAA": _bars(), "SPY": _bars(seed=5)}
    d0 = b["AAA"].index[40]
    tags = pd.DataFrame([
        {"ticker": "AAA", "day0": d0, "type": "downgrade", "sign": -1, "timing": "before bell", "filed": d0},
        {"ticker": "AAA", "day0": d0, "type": "senators", "sign": -1, "timing": "before bell", "filed": d0},
        {"ticker": "AAA", "day0": b["AAA"].index[50], "type": "upgrade", "sign": 1, "timing": "intraday", "filed": b["AAA"].index[50]},
        {"ticker": "AAA", "day0": b["AAA"].index[55], "type": "upgrade", "sign": 1, "timing": "intraday", "filed": b["AAA"].index[55]},
        {"ticker": "AAA", "day0": b["AAA"].index[55], "type": "downgrade", "sign": -1, "timing": "intraday", "filed": b["AAA"].index[55]},   # mixed -> net 0, dropped
        {"ticker": "AAA", "day0": b["AAA"].index[60], "type": "hearing", "sign": 0, "timing": "intraday", "filed": b["AAA"].index[60]},       # binary, dropped
    ])
    pt = LT.post_targets(tags, b, CFG)
    assert len(pt) == 2 and set(pt["sign"]) == {-1.0, 1.0}
    i = b["AAA"].index.get_loc(d0)
    exp = (b["AAA"]["close"].iloc[i] / b["AAA"]["open"].iloc[i] - 1) - (b["SPY"]["close"].iloc[i] / b["SPY"]["open"].iloc[i] - 1)
    assert abs(pt[pt.day0 == d0]["post"].iloc[0] - exp) < 1e-12              # before-bell headline: open-to-close, market adjusted
    j = b["AAA"].index.get_loc(b["AAA"].index[50])
    exp2 = (b["AAA"]["close"].iloc[j + 1] / b["AAA"]["close"].iloc[j] - 1) - (b["SPY"]["close"].iloc[j + 1] / b["SPY"]["close"].iloc[j] - 1)
    assert abs(pt[pt.sign == 1]["post"].iloc[0] - exp2) < 1e-12              # intraday headline: next close-to-close


def test_direction_post_noise_not_green_and_perfect_green_and_gate_needs_lift():
    cfg = copy.deepcopy(CFG)
    cfg["league"]["anchor"]["min_n"] = 20
    cfg["league"]["anchor"]["primary_start"] = "2026-01-01"
    cfg["league"]["anchor"]["selectivity"]["bootstrap_reps"] = 200
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2026-01-05", periods=200)
    sign = rng.choice([-1.0, 1.0], 200)
    good = pd.DataFrame({"ticker": "A", "day0": dates, "sign": sign, "timing": "before bell", "types": [["downgrade"]] * 200, "post": sign * 0.01, "next_close": sign * 0.01})
    noise = good.assign(post=rng.normal(size=200), next_close=rng.normal(size=200))
    dg, dn = LT.direction_post(good, cfg), LT.direction_post(noise, cfg)
    assert dg[(dg.group == "pooled") & (dg.target == "post")].iloc[0]["verdict"] == "GREEN"
    assert dn[(dn.group == "pooled") & (dn.target == "post")].iloc[0]["verdict"] != "GREEN"
    cov_bad = {"lift_after": 1.09}
    assert LT.gate(cov_bad, dg, cfg)["verdict"].startswith("PARK")
    assert LT.gate({"lift_after": 2.0}, dg, cfg)["verdict"].startswith("DIRECTION STAYS")
