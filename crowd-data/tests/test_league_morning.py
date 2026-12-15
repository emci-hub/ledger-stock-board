import copy

import numpy as np
import pandas as pd

from crowd_data import league_morning as LM
from crowd_data.config import load_config

CFG = load_config()


def test_land_after_bell_next_session_and_beyond_bars():
    idx = pd.bdate_range("2026-12-01", "2026-12-11")
    assert LM.land(pd.Timestamp("2026-12-10"), "after bell", idx) == pd.Timestamp("2026-12-11")
    assert LM.land(pd.Timestamp("2026-12-14"), "after bell", idx) == pd.Timestamp("2026-12-15")      # past the stored bars: business-day calendar
    assert LM.land(pd.Timestamp("2026-12-14"), "before bell", idx) == pd.Timestamp("2026-12-14")
    assert LM.land(pd.Timestamp("2026-12-12"), "intraday", idx) == pd.Timestamp("2026-12-14")        # a Saturday rolls to Monday


def test_sentence_never_forces_a_sign_on_binary_dose():
    r = {"own": [], "from_pillars": ["ORCL"], "prop_dose": 0.0, "prop_binary": 0.18, "stack": 0.0, "range_pos": 0.01, "iv_pct": 0.6, "iv_date": "2026-12-10"}
    s = LM.sentence("NVDA", r)
    assert "size flag only, direction abstains" in s and "near the bottom" in s and "signed +0.00" in s


def test_items_and_roles_by_rule():
    cal = pd.DataFrame([{"ticker": "ORCL", "date": pd.Timestamp("2026-12-14"), "timing": "after bell", "source": "manual", "sign": 0.0, "note": "earnings tonight"}])
    it = LM.items_today(cal, pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing", "headline"]), {"ORCL": pd.bdate_range("2026-12-01", "2026-12-11")}, CFG)
    assert it.iloc[0]["day0"] == pd.Timestamp("2026-12-15") and it.iloc[0]["sign"] == 0.0
    wts = pd.DataFrame({"pillar": ["H"] * 25 + ["C"] * 6, "name": [f"n{i}" for i in range(31)], "weight": [0.5] * 31})
    rk = pd.DataFrame({"ticker": ["H", "C"], "complex_signed_on_big": [0.8, 0.3], "big_days": [100, 100]})
    r = {x["ticker"]: x["role"] for x in LM.roles(wts, ["H", "C", "T"], rk, [], CFG, ["T"])}
    assert r == {"H": "complex hub", "C": "cluster driver", "T": "watchlist (too few big days)"}


def _world(tmp_path):
    rng = np.random.default_rng(11)
    idx = pd.bdate_range(end="2026-12-11", periods=900)
    hub = rng.normal(0, 0.01, len(idx))
    hub[::9] *= 7
    spy = rng.normal(0, 0.005, len(idx))
    names = {"HUB": hub + spy, "SPY": spy, "SMH": 0.3 * hub + spy}
    names["A0"] = 0.6 * hub + rng.normal(0, 0.01, len(idx)) + spy                 # a real follower
    for i in range(1, 7):
        names[f"A{i}"] = rng.normal(0, 0.01, len(idx)) + spy                        # layer peers that do not react to the hub
    st = tmp_path / "store" / "stocks"
    st.mkdir(parents=True)
    for t, r in names.items():
        c = 100 * np.cumprod(1 + r)
        pd.DataFrame({"date": idx, "open": c * 0.999, "high": c * 1.01, "low": c * 0.99, "close": c}).to_parquet(st / f"{t}.parquet")
    cfg = copy.deepcopy(CFG)
    tab = tmp_path / cfg["paper_desk"]["day"]["table_file"]
    tab.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"ticker": t, "date": idx[-1], "layer": "chips", "iv_pct": 0.62, "iv_missing": 0} for t in names if t not in ("SPY", "SMH")]
    pd.DataFrame(rows).to_parquet(tab)
    P = cfg["league"]["anchor"]["pillars"]
    P["named"] = ["HUB"]
    P["manual_anchors"] = [{"ticker": "HUB", "date": "2026-12-14", "timing": "after bell", "sign": 0, "note": "earnings tonight"}]
    return cfg


def test_end_to_end_binary_anchor_doses_size_on_followers_and_logs(tmp_path):
    cfg = _world(tmp_path)
    doc = LM.build(tmp_path, cfg, pd.Timestamp("2026-12-14 15:00", tz="UTC"))
    a = doc["names"]["A0"]
    assert a["prop_binary"] > 0 and a["prop_dose"] == 0.0 and a["lands"] == ["2026-12-15"] and "direction abstains" in a["text"]
    assert doc["pillars"][0]["ticker"] == "HUB" and doc["no_trade_call"] and doc["anchors"][0]["binary"]
    assert doc["timeline"].get("error") is None, doc["timeline"]
    assert set(doc["state_lines"]) >= set(doc["names"])      # every name with news has a state line (quiet board names get one too, see league_morning.build)
    tl = doc["timeline"]["by_ticker"]
    assert "A0" in tl and "pillar event" in tl["A0"]["events"][0]["label"] and "Both doors are shown" not in tl["A0"]["events"][0]["text"] and tl["A0"]["events"][0]["state"] == "wait"   # thin history in this world: no doors shown
    assert "NVDA" in tl and any(e["kind"] == "signed" and "Warren" in e["label"] for e in tl["NVDA"]["events"]) and "never invented" in tl["NVDA"]["events"][0]["text"] + tl["NVDA"]["events"][1]["text"]
    md = LM.cli(tmp_path, cfg)
    assert "no trade call" in md and "Timelines and scenarios" in md and "WAIT DAYS" in md and (tmp_path / "league" / "morning" / "morning_log.jsonl").exists() and (tmp_path / "reports" / "league_structure.json").exists()


def test_freshness_label_breadth_and_capped_extremes(tmp_path):
    cfg = _world(tmp_path)
    doc = LM.build(tmp_path, cfg, pd.Timestamp("2026-12-14 19:02", tz="UTC"))            # 14:02 ET = during the session
    assert doc["before_bell"] is False and "NOT before the bell" in LM.to_md(doc)
    assert any("as of 2026-12-11" in f for f in doc["freshness"]) and any("STALE" in f for f in doc["freshness"])      # no news stored in this world
    assert doc["breadth"]["names_checked"] >= 8
    pre = LM.build(tmp_path, cfg, pd.Timestamp("2026-12-14 13:00", tz="UTC"))             # 08:00 ET
    assert pre["before_bell"] is True


def test_shadow_tiers_label_events_and_change_no_numbers(tmp_path):
    cfg = _world(tmp_path)
    base = LM.build(tmp_path, cfg, pd.Timestamp("2026-12-14 15:00", tz="UTC"))["timeline"]["by_ticker"]
    cfg["league"]["anchor"]["tiers"]["shadow"] = True
    sh = LM.build(tmp_path, cfg, pd.Timestamp("2026-12-14 15:00", tz="UTC"))["timeline"]["by_ticker"]
    ev = {e["label"]: e for e in sh["NVDA"]["events"]}
    assert all("SHADOW tier" in e["text"] and "tier" in e for e in sh["NVDA"]["events"])
    assert [e["state"] for e in base["NVDA"]["events"]] == [e["state"] for e in sh["NVDA"]["events"]] and base["NVDA"]["stack"] == sh["NVDA"]["stack"]   # shadow only adds labels
    assert any(e["tier"] == "1" for e in ev.values()) and "stack_shadow" in sh["NVDA"]
