import copy

import numpy as np
import pandas as pd

from crowd_data import league_live as LV
from crowd_data import league_tags as LT
from crowd_data import league_tiers as TI
from crowd_data.config import load_config

CFG = load_config()


def _on():
    c = copy.deepcopy(CFG)
    L = c["league"]["anchor"]["live"]
    L["enabled"], L["extra_types"], L["cap_one_dose"] = True, True, True
    c["league"]["anchor"]["tiers"]["apply"] = True
    return c


def _cls(c, h, src="Reuters"):
    return LV.classify("NVDA", h, src, "u", pd.Timestamp("2026-12-14 17:00", tz="UTC"), c, TI.compile_rules(c), LT.compile_rules(c))


def test_one_dose_per_headline_and_new_types_stamp_good_news():
    c = _on()
    w = _cls(c, "Sen. Elizabeth Warren letter to Commerce Secretary Lutnick demands answers on Nvidia export license revocation")
    assert w["stamp"] == "bad" and w["tier"] == "1" and w["dose"] == -float(c["league"]["anchor"]["news_tag_dose"]) and len(w["types"].split(",")) == 1     # senators + demand_letter -> ONE dose
    g = _cls(c, "Verizon signs $1 billion dark-fiber deal for Google data centers: Reuters")
    assert g["stamp"] == "good" and g["dose"] > 0 and "contract_win" in g["types"]
    assert _cls(c, "Nvidia to acquire chip startup in $2B deal")["stamp"] == "wait"                 # acquisition is binary, never a forced sign
    r = _cls(c, "Alphabet reportedly targets $25B debt offering, record revenue seen", "Yahoo")
    assert r["tier"] == "3" and r["dose"] == 0.0                                                    # hype / rumor: stamp may exist, dose is zero
    assert _cls(c, "Nvidia moves in afternoon trading")["stamp"] == "untagged"
    off = _cls(copy.deepcopy(CFG), "Verizon signs $1 billion dark-fiber deal for Google data centers: Reuters")
    assert off["stamp"] == "untagged"                                                               # dials off: nothing new


def test_poll_is_incremental_stores_classification_and_doses_linked_names(tmp_path):
    c = _on()
    idx = pd.bdate_range("2026-11-02", "2026-12-18")
    st = tmp_path / "store" / "stocks"
    st.mkdir(parents=True)
    for t in ("AAA", "BBB", "SPY"):
        cl = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0, .01, len(idx)))
        pd.DataFrame({"date": idx, "open": cl, "high": cl * 1.01, "low": cl * .99, "close": cl}).to_parquet(st / f"{t}.parquet")
    nd = tmp_path / "store" / "talk" / "finnhub_news"
    nd.mkdir(parents=True)
    pd.DataFrame({"ticker": "AAA", "time": [pd.Timestamp("2026-12-14 14:00", tz="UTC")], "headline": ["old news"], "source": ["Yahoo"], "url": ["old"]}).to_parquet(nd / "AAA.parquet")
    (tmp_path / "league").mkdir()
    pd.DataFrame({"pillar": ["AAA"], "name": ["BBB"], "weight": [0.5]}).to_parquet(tmp_path / "league" / "pillar_weights.parquet")
    asked = []

    def get(path, params):
        asked.append(params)
        ts = int(pd.Timestamp("2026-12-14 15:30", tz="UTC").timestamp())
        return 200, [{"datetime": ts - 7200, "headline": "old news", "source": "Yahoo", "url": "old"},
                     {"datetime": ts, "headline": "AAA signs $1 billion deal with Meta", "source": "Reuters", "url": "new1"}]

    class Lim:
        def wait(self): pass
    now = pd.Timestamp("2026-12-14 16:00", tz="UTC")                     # 11:00 ET, Monday
    r = LV.poll(tmp_path, c, get, Lim(), now=now, tickers=["AAA"], update_timeline=False)
    assert r["new_headlines"] == 1 and r["n_errors"] == 0 and asked[0]["from"] == "2026-12-14" and asked[0]["to"] == "2026-12-14"      # recent days only
    n = r["new"].iloc[0]
    assert n["stamp"] == "good" and n["tier"] == "1" and n["dose"] > 0 and n["age_minutes"] == 30.0
    stored = pd.read_parquet(tmp_path / "store" / "talk" / "live" / "classified.parquet")
    assert {"tier", "types", "stamp", "dose", "received_at"} <= set(stored.columns)
    assert r["linked_dose_rows"] == 1 and float(r["linked"].iloc[0]["prop_dose"]) > 0 and r["linked"].iloc[0]["ticker"] == "BBB"
    again = LV.poll(tmp_path, c, get, Lim(), now=now + pd.Timedelta(minutes=5), tickers=["AAA"], update_timeline=False)
    assert again["new_headlines"] == 0                                    # same URLs are never re-processed
    assert "Newest classified" in LV.report_md(r)


def test_poll_respects_dial_hours_and_lock(tmp_path):
    class Lim:
        def wait(self): pass
    assert "dial" in LV.poll(tmp_path, CFG, None, Lim(), now=pd.Timestamp("2026-12-14 16:00", tz="UTC"))["skipped"]
    c = _on()
    assert "market hours" in LV.poll(tmp_path, c, None, Lim(), now=pd.Timestamp("2026-12-13 16:00", tz="UTC"))["skipped"]       # Sunday
    (tmp_path / c["league"]["anchor"]["live"]["out_dir"]).mkdir(parents=True)
    (tmp_path / c["league"]["anchor"]["live"]["out_dir"] / "poll.lock").write_text("x")
    assert "still running" in LV.poll(tmp_path, c, None, Lim(), now=pd.Timestamp("2026-12-14 16:00", tz="UTC"))["skipped"]


def test_batch_tags_obey_the_one_dose_cap():
    c = _on()
    idx = pd.bdate_range("2026-12-01", periods=15)
    b = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}, index=idx)
    news = pd.DataFrame({"time": pd.Timestamp("2026-12-07 15:00", tz="UTC"), "ticker": "A", "source": "Reuters", "url": "",
                         "headline": ["Sen. Elizabeth Warren letter demands answers from Nvidia"]})
    assert len(LT.tag_news(news, {"A": b}, c)) == 1                              # senators + demand_letter -> one row
    assert len(LT.tag_news(news, {"A": b}, copy.deepcopy(CFG))) == 2             # dial off: as before
