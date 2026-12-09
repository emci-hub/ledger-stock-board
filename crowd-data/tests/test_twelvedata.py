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
    td.run(CFG, tmp_path, series, only=["AAA", "BBB"], **kw)
    assert len(calls) == 2 * len(td.KINDS)                                                            # up to date: skipped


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
    assert set(pd.read_parquet(p)["adjust_basis"]) == {"vendor_factors"}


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
