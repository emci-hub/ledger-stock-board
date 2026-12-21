import pandas as pd

from crowd_data import league_calendar as LC
from crowd_data.config import load_config

CFG = load_config()


def test_parse_timing_and_filter():
    js = {"earningsCalendar": [{"symbol": "ORCL", "date": "2026-12-14", "hour": "amc"}, {"symbol": "ZZZ", "date": "2026-12-14", "hour": "bmo"}, {"symbol": "NVDA", "date": "2027-02-25", "hour": "dmh"}]}
    d = LC.parse(js, {"ORCL", "NVDA"})
    assert set(d["ticker"]) == {"ORCL", "NVDA"} and d.set_index("ticker").loc["ORCL", "timing"] == "after bell" and d.set_index("ticker").loc["NVDA", "timing"] == "intraday"


def test_fetch_one_call_merge_and_no_key_no_pull(tmp_path, monkeypatch):
    calls = []
    def get(path, params):
        calls.append((path, params))
        return 200, {"earningsCalendar": [{"symbol": "ORCL", "date": "2026-12-14", "hour": "amc"}]}
    st, n = LC.fetch(tmp_path, CFG, get, {"ORCL"}, pd.Timestamp("2026-12-14"))
    assert st == 200 and n == 1 and len(calls) == 1                                   # one request for the whole window
    LC.fetch(tmp_path, CFG, get, {"ORCL"}, pd.Timestamp("2026-12-14"))
    assert len(pd.read_parquet(tmp_path / CFG["league"]["anchor"]["calendar"]["store"])) == 1   # dedupe
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    assert LC.cli(tmp_path, CFG) == 2                                                 # no key, nothing fetched


def test_manual_replaces_stored_row_for_same_day_and_keeps_binary_sign_zero(tmp_path):
    LC.fetch(tmp_path, CFG, lambda p, q: (200, {"earningsCalendar": [{"symbol": "ORCL", "date": "2026-12-14", "hour": "bmo"}]}), {"ORCL"}, pd.Timestamp("2026-12-14"))
    u = LC.upcoming(tmp_path, CFG, {"ORCL"}, pd.Timestamp("2026-12-14"))
    r = u[u["ticker"] == "ORCL"]
    assert len(r) == 1 and r.iloc[0]["source"] == "manual" and r.iloc[0]["timing"] == "after bell" and r.iloc[0]["sign"] == 0.0


def test_a_full_page_is_split_so_the_near_dates_are_not_lost(tmp_path):
    cap = 4
    cfg = {**CFG, "league": {**CFG["league"], "anchor": {**CFG["league"]["anchor"], "calendar": {**CFG["league"]["anchor"]["calendar"], "page_cap": cap, "days_ahead": 7}}}}
    dates = [pd.Timestamp("2026-12-21") + pd.Timedelta(days=i) for i in range(8)]
    def get(path, q):
        a, b = pd.Timestamp(q["from"]), pd.Timestamp(q["to"])
        hit = [d for d in dates if a <= d <= b]
        if len(hit) >= cap:                                   # Finnhub: a full page keeps only the far end
            hit = hit[-cap:]
        return 200, {"earningsCalendar": [{"symbol": "NVDA", "date": str(d.date()), "hour": "amc"} for d in hit]}
    st, n = LC.fetch(tmp_path, cfg, get, {"NVDA"}, pd.Timestamp("2026-12-21"))
    got = pd.read_parquet(tmp_path / cfg["league"]["anchor"]["calendar"]["store"])
    assert st == 200 and len(got) == 8 and pd.Timestamp(got["date"].min()) == dates[0]


def test_names_the_bulk_feed_leaves_out_are_asked_for_one_by_one(tmp_path):
    def get(path, q):
        if q.get("symbol") == "TSM":
            return 200, {"earningsCalendar": [{"symbol": "TSM", "date": "2027-01-13", "hour": "bmo"}]}
        return 200, {"earningsCalendar": [{"symbol": "NVDA", "date": "2027-02-23", "hour": "amc"}]}
    LC.fetch(tmp_path, CFG, get, {"NVDA", "TSM", "ANT"}, pd.Timestamp("2026-12-21"))
    got = pd.read_parquet(tmp_path / CFG["league"]["anchor"]["calendar"]["store"]).set_index("ticker")
    assert set(got.index) == {"NVDA", "TSM"} and got.loc["TSM", "timing"] == "before bell"      # ANT has no date anywhere: stays absent, never guessed
