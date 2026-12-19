from datetime import date

import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.sources import twelvedata_stocks as td

CFG = load_config()


def body(n=5, start="2024-06-03"):
    d = pd.bdate_range(start, periods=n)
    return {"status": "ok", "values": [{"datetime": str(x.date()), "open": "10", "high": "11", "low": "9",
                                        "close": str(10 + i), "volume": "" if i == 0 else "1000"}
                                       for i, x in enumerate(d)]}


def no_actions(url, params):
    return {"query_execution_status": "Success", "rows": []}


class Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def test_fetch_writes_raw_prices_and_skips_fresh(tmp_path):
    calls = []

    def series(sym, start, end, adjust="none"):
        calls.append((sym, start, adjust))
        return body()

    kw = dict(log=lambda *_: None, today=date(2024, 6, 8))
    out = td.run(CFG, tmp_path, series, only=["AAA", "BBB"], **kw)
    assert out["results"]["AAA"]["ok"] and len(calls) == 2 * len(td.KINDS)            # raw + splits + all
    assert calls[0][1] == date.fromisoformat(CFG["training"]["stock_history_start"])   # one request from 2017
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "AAA.parquet")
    assert set(df["source"]) == {"twelvedata"} and df["close"].iloc[-1] == 14
    assert pd.isna(df["volume"].iloc[0])                                                # blank stays null
    last = pd.read_parquet(tmp_path / "store" / "stocks" / "AAA.parquet")["date"].max().date()
    td.run(CFG, tmp_path, series, only=["AAA", "BBB"], log=lambda *_: None, today=last)
    assert len(calls) == 2 * len(td.KINDS)                                                            # same-day close already stored: skipped
    td.run(CFG, tmp_path, series, only=["AAA"], log=lambda *_: None, today=date(2024, 6, 8))
    assert len(calls) > 2 * len(td.KINDS)                                                             # update_after_days 0: a day-old library is topped up (the Dec 18 close was skipped at 1)


def test_error_body_fails_that_ticker_only(tmp_path):
    def series(sym, start, end, adjust="none"):
        return {"status": "error", "code": 404, "message": "symbol not found"} if sym == "BAD" else body()

    out = td.run(CFG, tmp_path, series, only=["BAD", "OK"], log=lambda *_: None, today=date(2024, 6, 8))
    assert not out["results"]["BAD"]["ok"] and "symbol not found" in out["results"]["BAD"]["error"]
    assert out["results"]["OK"]["ok"]


def test_rate_window_waits_and_daily_budget_stops_cleanly(tmp_path):
    clock = Clock()
    b = td.Budget(CFG, tmp_path / "u.json", clock=clock, sleep=clock.sleep, today=date(2024, 6, 8))
    for _ in range(CFG["twelvedata"]["max_per_minute"] + 1):
        b.take()
    assert clock.slept and clock.slept[0] > 0                                           # 9th call waited
    b.used = CFG["twelvedata"]["daily_budget"]
    with pytest.raises(RuntimeError, match="budget"):
        b.take()
    again = td.Budget(CFG, tmp_path / "u.json", today=date(2024, 6, 8))
    assert again.left() == 0 or again.used > 0                                          # usage kept across runs
    assert td.Budget(CFG, tmp_path / "u.json", today=date(2024, 6, 9)).used == 0        # new day resets


def test_budget_used_up_marks_the_rest_for_tomorrow(tmp_path):
    b = td.Budget(CFG, tmp_path / "u.json", today=date(2024, 6, 8))
    b.used = CFG["twelvedata"]["daily_budget"] - len(td.KINDS)          # exactly one ticker's worth left
    out = td.run(CFG, tmp_path, lambda s, a, e, adjust="none": body(), only=["A", "B", "C"], log=lambda *_: None,
                 today=date(2024, 6, 8), budget=b)
    assert out["results"]["A"]["ok"]
    assert out["results"]["B"]["error"] == "daily budget used up" == out["results"]["C"]["error"]


def test_both_sources_at_once_never_clobber_and_feed_the_crosscheck(tmp_path):
    from crowd_data.crosscheck import backup_reference
    from crowd_data.sources import dolthub_stocks

    td.run(CFG, tmp_path, lambda s, a, e, adjust="none": body(), only=["AAA"], log=lambda *_: None,
           today=date(2024, 6, 8))
    rows = [{"date": str(d.date()), "act_symbol": "AAA", "open": "1", "high": "1", "low": "1", "close": "99",
             "volume": "5"} for d in pd.bdate_range("2024-06-03", periods=5)]

    def dolt(url, params):
        q = params["q"]
        if "`ohlcv`" in q and "2024-" in q:
            return {"query_execution_status": "Success", "rows": rows}
        return {"query_execution_status": "Success", "rows": []}

    dolthub_stocks.run(CFG, tmp_path, dolt, only=["AAA"], log=lambda *_: None, sleep=lambda s: None,
                       today=date(2024, 6, 8))
    main = pd.read_parquet(tmp_path / "store" / "stocks" / "AAA.parquet")
    assert set(main["source"]) == {"twelvedata"} and main["close"].iloc[-1] == 14       # primary kept
    ref = backup_reference(tmp_path, "dolthub_stocks")("AAA", list(pd.to_datetime(main["date"])))
    assert len(ref) == 5 and (ref == 99).all()                                         # backup ready to compare
    assert not list((tmp_path / "store" / "stocks").glob("*.tmp"))                     # no half-written files
    assert (tmp_path / "raw" / "dolthub_stocks" / "split.parquet").exists()            # DoltHub keeps its own raw dir


def test_library_keeps_one_row_per_ticker_per_day(tmp_path):
    b = body()
    b["values"] = b["values"] + b["values"][-2:]                       # a source repeating days
    td.run(CFG, tmp_path, lambda s, a, e, adjust="none": b, only=["AAA"], log=lambda *_: None, today=date(2024, 6, 8))
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "AAA.parquet")
    assert df["date"].is_unique and len(df) == 5


def test_library_written_before_the_split_fix_is_redone_and_saved_raw_costs_nothing(tmp_path):
    calls = []

    def series(sym, start, end, adjust="none"):
        calls.append(adjust)
        return body()

    kw = dict(only=["AAA"], log=lambda *_: None, today=date(2024, 6, 8))
    td.run(CFG, tmp_path, series, **kw)
    p = tmp_path / "store" / "stocks" / "AAA.parquet"
    old = pd.read_parquet(p).drop(columns=["adjust_basis"])                   # what the 2026-12-09 run wrote
    old.to_parquet(p, index=False)
    for suffix in (".splits", ".all"):
        (tmp_path / "raw" / "twelvedata" / f"AAA{suffix}.parquet").unlink()   # only raw prices were saved then
    calls.clear()
    out = td.run(CFG, tmp_path, series, **kw)
    assert out["results"]["AAA"]["ok"] and calls == ["splits", "all"]        # raw reused: 2 credits, not 3
    from crowd_data.adjust import VENDOR_BASIS
    assert set(pd.read_parquet(p)["adjust_basis"]) == {VENDOR_BASIS}


def test_403_is_not_retried(monkeypatch):
    import requests
    from crowd_data.dolthub import DoltHubRefused, http_json
    hits = []

    class R:
        status_code = 403

    monkeypatch.setattr(requests, "get", lambda *a, **k: hits.append(1) or R())
    with pytest.raises(DoltHubRefused):
        http_json(CFG)("u", {"q": "x"})
    assert len(hits) == 1


# ---- daily updates and the FMP fallback ----

class Feed:
    """Fake vendor: one bar per business day in the asked range; records (symbol, start, adjust) per call."""

    def __init__(self, jump_on=None):
        self.calls, self.jump_on = [], jump_on

    def __call__(self, sym, start, end, adjust="none"):
        self.calls.append((sym, str(start), adjust))
        days = pd.bdate_range(start, end)
        vals = []
        for d in days:
            c = 100 + (d - pd.Timestamp("2024-01-01")).days * 0.01          # same price for a day on every call
            if self.jump_on and d >= pd.Timestamp(self.jump_on) and adjust == "none":
                c /= 2                                                     # a 2:1 split in the raw prices
            vals.append({"datetime": str(d.date()), "open": c, "high": c, "low": c, "close": c, "volume": 10})
        return {"status": "ok", "values": vals}


Q = dict(log=lambda *_: None)


def test_next_day_fetches_only_the_newest_days_for_one_credit(tmp_path):
    feed = Feed()
    td.run(CFG, tmp_path, feed, only=["AAA"], today=date(2024, 6, 7), **Q)
    assert len(feed.calls) == len(td.KINDS)
    feed.calls.clear()
    out = td.run(CFG, tmp_path, feed, only=["AAA"], today=date(2024, 6, 12), **Q)
    assert out["results"]["AAA"]["ok"] and [c[2] for c in feed.calls] == ["none"]      # 1 credit, raw only
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "AAA.parquet")
    assert str(df["date"].max().date()) == "2024-06-12" and df["date"].is_unique
    assert df["split_factor"].iloc[-1] == 1.0


def test_split_sized_move_in_the_new_days_forces_a_full_download(tmp_path):
    td.run(CFG, tmp_path, Feed(), only=["AAA"], today=date(2024, 6, 7), **Q)
    feed = Feed(jump_on="2024-06-11")
    td.run(CFG, tmp_path, feed, only=["AAA"], today=date(2024, 6, 12), **Q)
    assert [c[2] for c in feed.calls] == ["none", "none", "splits", "all"]             # tail, then full


def test_full_download_again_after_full_refresh_days(tmp_path):
    td.run(CFG, tmp_path, Feed(), only=["AAA"], today=date(2024, 6, 3), **Q)
    feed = Feed()
    later = date(2024, 6, 3) + pd.Timedelta(days=CFG["twelvedata"]["full_refresh_days"]).to_pytimedelta()
    td.run(CFG, tmp_path, feed, only=["AAA"], today=later, **Q)
    assert len(feed.calls) == len(td.KINDS)


def fmp_body(sym, start, end, adjust="none"):
    days = pd.bdate_range(start, end)
    key = "close" if adjust == "splits" else "adjClose"
    return [{"symbol": sym, "date": str(d.date()), key: 50.0, "volume": 5} for d in reversed(days)]   # newest first


def test_fmp_takes_over_when_twelve_data_budget_is_used_up(tmp_path):
    from crowd_data.sources import fmp_stocks
    b = td.Budget(CFG, tmp_path / "u.json", today=date(2024, 6, 7))
    b.used = CFG["twelvedata"]["daily_budget"] - len(td.KINDS)                          # one ticker's worth
    fmp = td.Vendor("fmp", fmp_body, fmp_stocks.to_rows,
                    td.Budget(CFG, tmp_path / "f.json", today=date(2024, 6, 7), section="fmp"))
    out = td.run(CFG, tmp_path, Feed(), only=["AAA", "BBB"], today=date(2024, 6, 7), budget=b, fallbacks=[fmp], **Q)
    assert out["results"]["AAA"]["ok"] and out["results"]["BBB"]["ok"]
    assert out["credits_used_by_source"] == {"twelvedata": CFG["twelvedata"]["daily_budget"], "fmp": len(td.KINDS)}
    bbb = pd.read_parquet(tmp_path / "store" / "stocks" / "BBB.parquet")
    assert set(bbb["source"]) == {"fmp"} and bbb["date"].is_monotonic_increasing and bbb["close"].iloc[0] == 50.0


def test_fmp_error_reply_is_a_clear_failure_not_empty_data():
    from crowd_data.sources import fmp_stocks
    with pytest.raises(IOError, match="Premium"):
        fmp_stocks.to_rows({"Error Message": "Premium Query Parameter: special endpoint"}, "AAA")


def test_every_budget_used_up_stops_cleanly(tmp_path):
    from crowd_data.sources import fmp_stocks
    b = td.Budget(CFG, tmp_path / "u.json", today=date(2024, 6, 7))
    b.used = CFG["twelvedata"]["daily_budget"]
    fb = td.Budget(CFG, tmp_path / "f.json", today=date(2024, 6, 7), section="fmp")
    fb.used = CFG["fmp"]["daily_budget"]
    fmp = td.Vendor("fmp", fmp_body, fmp_stocks.to_rows, fb)
    out = td.run(CFG, tmp_path, Feed(), only=["AAA", "BBB"], today=date(2024, 6, 7), budget=b, fallbacks=[fmp], **Q)
    assert {r["error"] for r in out["results"].values()} == {"daily budget used up"}


def test_override_added_after_a_run_redoes_that_ticker_from_saved_raw(tmp_path):
    calls = []

    def series(sym, start, end, adjust="none"):
        calls.append(sym)
        return body(n=10)

    kw = dict(only=["AAA"], log=lambda *_: None, today=date(2024, 6, 14))
    td.run(CFG, tmp_path, series, **kw)
    first = str(pd.bdate_range("2024-06-03", periods=10)[4].date())
    cfg = {**CFG, "adjust": {**CFG["adjust"], "history_start_overrides": {"AAA": first}}}
    calls.clear()
    out = td.run(cfg, tmp_path, series, **kw)
    assert out["results"]["AAA"]["ok"] and not out["results"]["AAA"].get("skipped")
    assert calls == []                                                 # raw was saved: no credit spent
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "AAA.parquet")
    assert pd.Timestamp(df["date"].min()) == pd.Timestamp(first)
    again = td.run(cfg, tmp_path, series, **kw)
    assert again["results"]["AAA"].get("skipped")                       # done once, then left alone


def test_daily_price_run_covers_exactly_the_live_list():
    from crowd_data.config import load_config
    from crowd_data import universe as UNI
    cfg = load_config()
    live = set(UNI.live_prices(cfg))
    assert not cfg["twelvedata"]["daily_extra"]                     # old extras retired
    assert UNI.frozen(cfg) <= live                                  # every frozen name priced
    assert set(cfg["league"]["universe_ai"]["benchmarks"]) <= live  # SPY / QQQ / SMH
    assert len(live) < 60                                           # the 20-minute task limit needs a short list
    assert UNI.shown(cfg) == UNI.frozen(cfg)


def test_http_series_asks_past_the_exclusive_end_date_and_keeps_only_closed_sessions(monkeypatch):
    from datetime import date
    from crowd_data.config import load_config
    cfg = load_config()
    seen = {}

    class R:
        def json(self):
            return {"status": "ok", "values": [{"datetime": "2026-12-11"}, {"datetime": "2026-12-14"}, {"datetime": "2026-12-15"}]}

    def fake_get(url, timeout=None, params=None):
        seen.update(params)
        return R()
    monkeypatch.setenv(cfg["twelvedata"]["key_env"], "x")
    monkeypatch.setattr(td.requests, "get", fake_get)
    body = td.http_series(cfg)("AMD", date(2026, 12, 8), date(2026, 12, 15))
    assert seen["end_date"] == "2026-12-16"                                           # one day past today
    assert [v["datetime"] for v in body["values"]] == ["2026-12-11", "2026-12-14"]     # today's unfinished bar is dropped
