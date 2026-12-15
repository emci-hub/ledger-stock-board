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


def _off():
    """The pre-Amendment-13 behaviour, kept only so the tests can prove what the types add (nothing in the app ships off)."""
    c = copy.deepcopy(CFG)
    L = c["league"]["anchor"]["live"]
    L["enabled"] = L["extra_types"] = L["cap_one_dose"] = L["info_types"] = L["relevance"] = False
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
    off = _cls(_off(), "Verizon signs $1 billion dark-fiber deal for Google data centers: Reuters")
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
    assert "dial" in LV.poll(tmp_path, _off(), None, Lim(), now=pd.Timestamp("2026-12-14 16:00", tz="UTC"))["skipped"]
    c = _on()
    assert "market hours" in LV.poll(tmp_path, c, None, Lim(), now=pd.Timestamp("2026-12-13 16:00", tz="UTC"))["skipped"]       # Sunday
    (tmp_path / c["league"]["anchor"]["live"]["out_dir"]).mkdir(parents=True)
    (tmp_path / c["league"]["anchor"]["live"]["out_dir"] / "poll.lock").write_text("x")
    assert "still going" in LV.poll(tmp_path, c, None, Lim(), now=pd.Timestamp("2026-12-14 16:00", tz="UTC"))["skipped"]


def test_batch_tags_obey_the_one_dose_cap():
    c = _on()
    idx = pd.bdate_range("2026-12-01", periods=15)
    b = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}, index=idx)
    news = pd.DataFrame({"time": pd.Timestamp("2026-12-07 15:00", tz="UTC"), "ticker": "A", "source": "Reuters", "url": "",
                         "headline": ["Sen. Elizabeth Warren letter demands answers from Nvidia"]})
    assert len(LT.tag_news(news, {"A": b}, c)) == 1                              # senators + demand_letter -> one row
    assert len(LT.tag_news(news, {"A": b}, _off())) == 2             # dial off: as before


def _world(tmp_path, tickers=("AAA", "BBB")):
    idx = pd.bdate_range("2026-11-02", "2026-12-18")
    st = tmp_path / "store" / "stocks"
    st.mkdir(parents=True, exist_ok=True)
    for t in (*tickers, "SPY"):
        cl = 100 * np.cumprod(1 + np.random.default_rng(1).normal(0, .01, len(idx)))
        pd.DataFrame({"date": idx, "open": cl, "high": cl * 1.01, "low": cl * .99, "close": cl}).to_parquet(st / f"{t}.parquet")
    nd = tmp_path / "store" / "talk" / "finnhub_news"
    nd.mkdir(parents=True, exist_ok=True)
    for t in tickers:
        pd.DataFrame({"ticker": t, "time": [pd.Timestamp("2026-12-10 14:00", tz="UTC")], "headline": ["x"], "source": ["Yahoo"], "url": [f"old{t}"]}).to_parquet(nd / f"{t}.parquet")


def test_same_story_from_two_pipes_is_one_dose_and_records_both_pipes(tmp_path):
    c = _on()
    _world(tmp_path)
    now = pd.Timestamp("2026-12-14 16:00", tz="UTC")
    a = LV.ingest(tmp_path, c, [{"ticker": "AAA", "time": now - pd.Timedelta(minutes=1), "headline": "AAA signs $1 billion deal with Meta", "source": "Benzinga (Alpaca)", "url": "alpaca:1"}], "alpaca", now)
    b = LV.ingest(tmp_path, c, [{"ticker": "AAA", "time": now, "headline": "AAA Signs $1 Billion Deal With Meta", "source": "Yahoo", "url": "https://finnhub.io/x"}], "finnhub", now + pd.Timedelta(minutes=3))
    assert len(a) == 1 and len(b) == 0                                                      # the second copy gets no dose
    stored = pd.read_parquet(tmp_path / "store" / "talk" / "live" / "classified.parquet")
    assert len(stored) == 1 and stored.iloc[0]["pipe"] == "alpaca" and stored.iloc[0]["also_seen_by"] == "finnhub"


def test_sec_pipe_makes_paper_tier_records_and_never_reprocesses(tmp_path):
    c = _on()
    _world(tmp_path)
    now = pd.Timestamp("2026-12-14 16:00", tz="UTC")
    subs = {"filings": {"recent": {"accessionNumber": ["0001-26-000001", "0001-26-000002"], "form": ["8-K", "4"], "items": ["4.02,9.01", ""], "primaryDocument": ["a.htm", "b.xml"],
                                   "acceptanceDateTime": ["2026-12-14T15:55:00.000Z", "2026-12-14T15:56:00.000Z"]}}}
    calls = []

    def gj(url):
        calls.append(url)
        return subs
    r = LV.sec_poll(tmp_path, c, gj, {"AAA": 1234}, now=now, update_timeline=False)
    assert r["new_headlines"] == 1 and calls[0].endswith("CIK0000001234.json")                # Form 4 is not in sec_forms
    n = r["new"].iloc[0]
    assert n["tier"] == "1" and n["stamp"] == "bad" and "sec_nonreliance" in n["types"] and n["source"] == "SEC EDGAR"
    assert LV.sec_poll(tmp_path, c, gj, {"AAA": 1234}, now=now + pd.Timedelta(minutes=5), update_timeline=False)["new_headlines"] == 0
    wait = LV.sec_rows({"filings": {"recent": {"accessionNumber": ["x"], "form": ["8-K"], "items": ["2.02"], "primaryDocument": ["d.htm"], "acceptanceDateTime": ["2026-12-14T16:00:00.000Z"]}}}, "AAA", 1, c, now - pd.Timedelta(days=1), set())
    assert LV.classify("AAA", wait[0]["headline"], "SEC EDGAR", "u", wait[0]["time"], c, TI.compile_rules(c), LT.compile_rules(c), None, wait[0]["types_override"], "1")["stamp"] == "wait"


def test_alpaca_stream_reads_for_our_tickers_only_and_failures_flag_the_pipe(tmp_path):
    c = _on()
    _world(tmp_path)
    now = pd.Timestamp("2026-12-14 16:00", tz="UTC")
    import json as _j

    class WS:
        def __init__(self, msgs): self.msgs, self.sent = list(msgs), []
        def send(self, s): self.sent.append(s)
        def recv(self, timeout=None):
            if self.msgs:
                return self.msgs.pop(0)
            raise TimeoutError
        def close(self): pass
    good = WS([_j.dumps([{"T": "success", "msg": "connected"}]), _j.dumps([{"T": "success", "msg": "authenticated"}]), _j.dumps([{"T": "subscription", "news": ["*"]}]),
               _j.dumps([{"T": "n", "id": 7, "headline": "AAA beats estimates, raises outlook", "created_at": "2026-12-14T15:59:30Z", "url": "https://b/7", "symbols": ["AAA", "ZZZ"]}])])
    r = LV.alpaca_listen(tmp_path, c, lambda u: good, "k", "s", 1.0, now=now, update_timeline=False)
    assert r["new_headlines"] == 1 and r["new"].iloc[0]["stamp"] == "good" and r["new"].iloc[0]["pipe"] == "alpaca"
    assert LV.health(tmp_path, c, now)["alpaca"]["status"] == "ok"
    bad = WS([_j.dumps([{"T": "success", "msg": "connected"}]), _j.dumps([{"T": "error", "code": 402, "msg": "auth failed"}])])
    r2 = LV.alpaca_listen(tmp_path, c, lambda u: bad, "k", "s", 1.0, now=now + pd.Timedelta(minutes=1), update_timeline=False)
    assert r2["n_errors"] == 1 and LV.health(tmp_path, c, now)["alpaca"]["last_error"]
    h = LV.health(tmp_path, c, now + pd.Timedelta(minutes=60))
    assert h["alpaca"]["status"] == "STALE" and h["sec"]["status"] == "never run"


def test_news_newer_than_price_bars_still_lands_and_doses_linked_names(tmp_path):
    c = _on()
    _world(tmp_path)                                                            # bars end 2026-12-18 here; make the news land beyond them
    ts = pd.Timestamp("2026-12-21 15:00", tz="UTC")                             # Monday after the last bar
    r = LV.classify("AAA", "AAA signs $1 billion deal with Meta", "Reuters", "u", ts, c, TI.compile_rules(c), LT.compile_rules(c), pd.bdate_range("2026-11-02", "2026-12-18"))
    assert r["day0"] == "2026-12-21"                                            # calendar fallback, not empty
    assert LT.calendar_day(pd.Timestamp("2026-12-14 22:00", tz="UTC"), c) == pd.Timestamp("2026-12-15")   # after the bell -> next session


def test_off_topic_headlines_get_no_dose_and_rotation_covers_everyone(tmp_path):
    c = _on()
    c["league"]["anchor"]["live"]["relevance"] = True
    al = {"MSFT": {"microsoft", "azure"}}
    on = LV.classify("MSFT", "Apple signs $1 billion wind-power deal", "Reuters", "u", pd.Timestamp("2026-12-14 17:00", tz="UTC"), c, TI.compile_rules(c), LT.compile_rules(c), None, aliases=al)
    assert on["stamp"] == "off_topic" and on["dose"] == 0.0 and on["relevant"] is False
    ok = LV.classify("MSFT", "Microsoft signs $1 billion deal with OpenAI", "Reuters", "u", pd.Timestamp("2026-12-14 17:00", tz="UTC"), c, TI.compile_rules(c), LT.compile_rules(c), None, aliases=al)
    assert ok["stamp"] == "good" and ok["dose"] > 0
    names = [f"T{i}" for i in range(60)] + ["NVDA"]
    c["league"]["anchor"]["live"]["rest_per_cycle"] = 25
    seen = set()
    for _ in range(3):
        got = LV.pick_tickers(tmp_path, c, sorted(names))
        seen |= set(got)
        assert "NVDA" in got and len(got) <= 25 + 8
    assert seen >= set(names)                                                   # three cycles cover all 61


def test_relevance_is_not_fooled_by_tickers_that_are_english_words():
    wt = {"ON", "NOW", "NET"}
    al = {"ON": {"on semiconductor", "onsemi"}, "NOW": {"servicenow"}, "NVDA": {"nvidia"}}
    assert LV.relevance("ON", "Stocks move on Fed news as markets rise", al, wt) is False       # the word "on" is not ON Semiconductor
    assert LV.relevance("ON", "ON Semiconductor upgraded by BofA", al, wt) is True
    assert LV.relevance("ON", "Chip stocks: Analog Devices and onsemi slide (ON)", al, wt) is True
    assert LV.relevance("NOW", "What to do now with your portfolio", al, wt) is False
    assert LV.relevance("NOW", "ServiceNow beats estimates", al, wt) is True
    assert LV.relevance("NVDA", "NVDA stock gains", al, wt) is True and LV.relevance("NVDA", "Apple signs wind deal", al, wt) is False
    assert LV.relevance("ZZZ", "anything", al, wt) is False                                      # unknown company name: only the written symbol counts
    assert LV.relevance("ZZZ", "ZZZ jumps", al, wt) is True


def test_alpaca_greeting_alone_is_not_a_login(tmp_path):
    c = _on()
    _world(tmp_path)
    import json as _j

    class WS:
        def __init__(self): self.msgs = [_j.dumps([{"T": "success", "msg": "connected"}])]
        def send(self, s): pass
        def recv(self, timeout=None):
            if self.msgs:
                return self.msgs.pop(0)
            raise TimeoutError
        def close(self): pass
    r = LV.alpaca_listen(tmp_path, c, lambda u: WS(), "k", "s", 1.0, now=pd.Timestamp("2026-12-14 16:00", tz="UTC"), update_timeline=False)
    assert r["n_errors"] == 1


def test_alpaca_rest_poll_is_incremental_and_dedups_against_finnhub(tmp_path):
    c = _on()
    _world(tmp_path)
    now = pd.Timestamp("2026-12-14 16:00", tz="UTC")
    calls = []
    page1 = {"news": [{"id": 1, "headline": "AAA beats estimates, raises outlook", "created_at": "2026-12-14T15:50:00Z", "url": "https://b/1", "symbols": ["AAA", "ZZZ"]}], "next_page_token": "t2"}
    page2 = {"news": [{"id": 2, "headline": "Quiet note", "created_at": "2026-12-14T15:55:00Z", "url": "https://b/2", "symbols": ["AAA"]}], "next_page_token": None}

    def get(url):
        calls.append(url)
        return page2 if "page_token=t2" in url else page1
    r = LV.alpaca_poll(tmp_path, c, get, now=now, update_timeline=False)
    assert r["new_headlines"] == 2 and r["pages"] == 2 and len(calls) == 2
    assert LV.health(tmp_path, c, now)["alpaca"]["status"] == "ok"
    calls.clear()
    LV.alpaca_poll(tmp_path, c, lambda u: calls.append(u) or {"news": []}, now=now + pd.Timedelta(minutes=5), update_timeline=False)
    assert "start=2026-12-14T15:55:01Z" in calls[0]                       # incremental: asks only for what is newer than the last article


def test_live_cycle_one_pipe_failing_does_not_stop_the_rest(tmp_path):
    c = _on()
    _world(tmp_path)

    def boom():
        raise RuntimeError("down")
    ok = lambda: {"new": pd.DataFrame(columns=["stamp"]), "new_headlines": 0}
    res = LV.live_cycle(tmp_path, c, {"finnhub": boom, "sec": ok})
    assert "down" in res["finnhub"]["error"] and res["sec"]["new_headlines"] == 0 and res["timeline_ms"] is None
    assert LV.health(tmp_path, c)["finnhub"]["status"] != "ok"
