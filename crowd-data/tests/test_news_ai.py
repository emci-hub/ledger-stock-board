"""Step 1c AI news reader: headline parsing, resumable fetch, cached tagging, events, measured impact, hand check.
No network and no model calls (fake callables)."""
import copy

import numpy as np
import pandas as pd

from crowd_data import drivers as DR, news_ai as NA
from crowd_data.config import load_config

CFG = load_config()
FEED = {"feed": [
    {"title": "NVIDIA CEO steps down", "summary": "Shares fall.", "source": "X", "url": "u1",
     "time_published": "20240305T213000", "ticker_sentiment": [{"ticker": "NVDA", "ticker_sentiment_score": "-0.4",
                                                                  "relevance_score": "0.9"}]},
    {"title": "Top 10 stocks", "summary": "", "source": "Y", "url": "u2", "time_published": "20240306T120000",
     "ticker_sentiment": []}]}


def test_dial_off_and_schema_has_no_size_field():
    assert not CFG["driver_lab"]["news_ai"]["enabled"] and not CFG["driver_lab"]["news_ai"]["use_in_tags"]
    sch = NA.schema(CFG, ["AMD", "NVDA"])
    assert "impact" not in str(sch["properties"]) and sch["properties"]["related"]["items"]["enum"] == ["AMD", "NVDA"]
    assert "Do not estimate how big" in NA.system_prompt(CFG)


def test_parse_feed_keeps_av_sentiment_separate():
    df = NA.parse_feed(FEED, "NVDA")
    assert df.loc[0, "av_sentiment"] == -0.4 and np.isnan(df.loc[1, "av_sentiment"])
    assert df.loc[0, "published"] == pd.Timestamp("2024-03-05 21:30", tz="UTC")


def test_fetch_resumes_and_stops_on_limit(tmp_path):
    cfg = copy.deepcopy(CFG)
    cfg["driver_lab"]["news_ai"].update({"start": "2024-01-01", "end": "2024-06-30", "window_days": 90, "daily_budget": 1})
    calls = []

    def get(params):
        calls.append(params)
        return FEED
    out = NA.fetch(cfg, tmp_path, get, ["NVDA"], log=lambda *_: None)
    assert out["calls"] == 1 and not out["finished"]
    out = NA.fetch(cfg, tmp_path, get, ["NVDA"], log=lambda *_: None)
    assert calls[1]["time_from"].startswith("20240331")                 # second window, not the first again
    assert len(NA.read_news(tmp_path, "NVDA")) == 2                      # de-duplicated by url
    cfg["driver_lab"]["news_ai"]["daily_budget"] = 5
    out = NA.fetch(cfg, tmp_path, lambda p: {"Note": "limit"}, ["NVDA"], log=lambda *_: None)
    assert not out["finished"]


def test_tag_caches_by_url_and_skips_failures(tmp_path):
    (tmp_path / "store" / "news").mkdir(parents=True)
    NA.parse_feed(FEED, "NVDA").to_parquet(tmp_path / "store" / "news" / "NVDA.parquet")
    calls = []

    def call(title, summary, ticker):
        calls.append(title)
        if title.startswith("Top"):
            return None                                                   # refusal / bad output = not tagged
        return {"event_type": "LEADER_CHANGE", "scope": "COMPANY", "direction": "down", "related": ["AMD"],
                "confidence": 0.9, "reason": "CEO left"}
    NA.tag(CFG, tmp_path, call, ["NVDA"], log=lambda *_: None)
    NA.tag(CFG, tmp_path, call, ["NVDA"], log=lambda *_: None)
    t = NA.read_tags(tmp_path, "NVDA")
    assert len(t) == 1 and t.loc[0, "related"] == "AMD"
    assert calls.count("NVIDIA CEO steps down") == 1                      # cached: paid for once


def test_events_known_at_open_confidence_and_driver():
    days = pd.bdate_range("2024-03-01", periods=10)
    tags = pd.DataFrame({"url": ["u1", "u2", "u3"], "published": pd.to_datetime(
        ["2024-03-05T21:30:00Z", "2024-03-06T12:00:00Z", "2024-03-07T13:00:00Z"]),
        "event_type": ["LEADER_CHANGE", "NOT_NEWS", "PRODUCT_LAUNCH"], "scope": ["COMPANY", "COMPANY", "COMPANY"],
        "direction": ["down", "unclear", "up"], "confidence": [0.9, 0.9, 0.3], "reason": ["a", "b", "c"]})
    ev = NA.events(tags, days, CFG)
    assert len(ev) == 1 and ev.loc[0, "date"] == pd.Timestamp("2024-03-06")   # after the close -> next open
    assert ev.loc[0, "hint"] == "D4" and ev.loc[0, "severity"] == -1
    t = DR.tag_days(days, ev, {}, CFG).set_index("date")
    assert t.loc[pd.Timestamp("2024-03-06"), "drivers"] == "D4" and t.loc[pd.Timestamp("2024-03-05"), "regime"] == "QUIET"


def test_impact_is_measured_and_uncapped():
    mv = pd.DataFrame({"type": ["AI_SCANDAL"] * 3 + ["AI_EARNINGS"] * 2, "direction": ["down"] * 3 + ["up"] * 2,
                       "m0": [-14.0, -9.0, 2.0, 3.0, -1.0]})
    t = NA.impact_table(mv).set_index("type")
    assert t.loc["AI_SCANDAL", "median_abs_x"] == 9.0                    # well past any 3-point scale
    assert t.loc["AI_SCANDAL", "share_same_way"] == round(2 / 3, 2) and t.loc["AI_EARNINGS", "share_same_way"] == 0.5


def test_hand_check_agreement():
    lab = pd.DataFrame({"ai_type": ["DEAL", "SCANDAL", "OTHER"], "ai_direction": ["up", "down", "unclear"],
                        "human_type": ["DEAL", "LEGAL_PROBE", ""], "human_direction": ["up", "down", ""]})
    assert NA.agreement(lab) == {"n": 2, "type_agree": 0.5, "direction_agree": 1.0}
