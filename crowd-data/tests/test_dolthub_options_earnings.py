import re
import subprocess
from datetime import date

import pandas as pd
import pytest

from crowd_data.clean_options import read_options
from crowd_data.config import load_config
from crowd_data.dolthub import Dolt
from crowd_data.schema import validate
from crowd_data.sources import dolthub_earnings, dolthub_options

CFG = load_config()

CHAIN = [
    {"date": d, "act_symbol": "NVDA", "expiration": "2024-07-19", "strike": k, "call_put": cp,
     "bid": b, "ask": a, "vol": 0.55, "delta": 0.5, "gamma": 0.01, "theta": -0.1, "vega": 0.2, "rho": 0.01}
    for d in ("2024-06-07", "2024-06-10")
    for k, cp, b, a in ((120.0, "Call", 5.0, 5.2), (120.0, "Put", 3.0, 3.1))
] + [{"date": "2024-06-10", "act_symbol": "AMD", "expiration": "2024-07-19", "strike": 160.0, "call_put": "Put",
      "bid": 4.0, "ask": 4.2, "vol": 0.4, "delta": -0.4, "gamma": 0.01, "theta": -0.1, "vega": 0.2, "rho": -0.01}]


def fake_reader(tickers, start, end):
    rows = [r for r in CHAIN if r["act_symbol"] in tickers and str(start) <= r["date"] <= str(end)]
    return pd.DataFrame(rows, columns=dolthub_options.COLS)


def stock_file(root, ticker="NVDA"):
    d = root / "store" / "stocks"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": pd.to_datetime(["2024-06-07", "2024-06-10"]), "ticker": ticker,
                  "close": [1208.88, 121.79], "adj_close": [120.888, 121.79]}).to_parquet(d / f"{ticker}.parquet")


def test_options_clean_schema_iv_and_nulls(tmp_path):
    stock_file(tmp_path)
    out = dolthub_options.run(CFG, tmp_path, fake_reader, only=["NVDA", "AMD", "NOPE"],
                              log=lambda *_: None, today=date(2024, 12, 31))
    assert out["results"]["NVDA"]["ok"] and out["results"]["AMD"]["ok"]
    assert out["results"]["NOPE"] == {"ok": True, "skipped": "no options in DoltHub"}   # nothing there: not a failure
    df = read_options(tmp_path / "store", "NVDA", CFG)
    assert validate(df) == []
    assert set(df["source"]) == {"dolthub_options"}
    assert (df["iv"] == 0.55).all()                         # `vol` is implied volatility, renamed iv
    assert df["open_interest"].isna().all() and df["volume"].isna().all()   # never filled
    assert set(df["type"]) == {"C", "P"}
    assert df[df["date"] == "2024-06-07"]["underlying_close"].iloc[0] == 1208.88   # raw close joined
    amd = read_options(tmp_path / "store", "AMD", CFG)
    assert amd["underlying_close"].isna().all()             # no stock file yet: left null
    assert not out["results"]["AMD"]["underlying_joined"]


def test_options_resume_skips_finished_years(tmp_path):
    calls = []

    def counting(tickers, start, end):
        calls.append(start.year)
        return fake_reader(tickers, start, end)

    kw = dict(only=["NVDA"], log=lambda *_: None, today=date(2025, 3, 1))
    dolthub_options.run(CFG, tmp_path, counting, **kw)
    first = list(calls)
    dolthub_options.run(CFG, tmp_path, counting, **kw)
    assert set(calls[len(first):]) == {2025}               # only the current year is refetched


def test_options_stopped_year_resumes_from_last_slice(tmp_path):
    """Ctrl+C mid-year keeps the finished slices; the same command picks up after the last one."""
    import copy
    cfg = copy.deepcopy(CFG)
    cfg["dolthub"]["options_start"] = "2024-01-01"
    starts, logs = [], []

    def dies_in_june(tickers, start, end):
        starts.append(start)
        if start.month == 6:
            raise KeyboardInterrupt
        return fake_reader(tickers, start, end)

    kw = dict(only=["NVDA"], today=date(2024, 12, 31))
    with pytest.raises(KeyboardInterrupt):
        dolthub_options.run(cfg, tmp_path, dies_in_june, log=lambda *_: None, **kw)
    assert (tmp_path / "raw" / "dolthub_options" / "2024.partial.json").exists()

    first = len(starts)
    out = dolthub_options.run(cfg, tmp_path, fake_reader_logged(starts), log=logs.append, **kw)
    assert min(starts[first:]) >= starts[first - 1]           # finished slices not read again
    assert any("resuming" in m for m in logs) and any("through" in m for m in logs)
    assert out["results"]["NVDA"]["ok"]
    assert len(read_options(tmp_path / "store", "NVDA", CFG)) == 4   # nothing lost, nothing doubled
    assert not (tmp_path / "raw" / "dolthub_options" / "2024.partial.json").exists()


def fake_reader_logged(starts):
    def read(tickers, start, end):
        starts.append(start)
        return fake_reader(tickers, start, end)
    return read


def test_local_reader_builds_date_first_query(tmp_path):
    cfg = load_config()
    cfg["dolthub"]["options_clone_dir"] = str(tmp_path)
    seen = {}

    def fake_run(cmd, cwd, capture_output, text, check):
        seen["cmd"], seen["cwd"] = cmd, cwd
        csv = pd.DataFrame(CHAIN[:2], columns=dolthub_options.COLS).to_csv(index=False)
        return subprocess.CompletedProcess(cmd, 0, stdout=csv)

    df = dolthub_options.local_reader(cfg, run=fake_run)(["NVDA"], date(2024, 1, 1), date(2024, 12, 31))
    sql = seen["cmd"][-1]
    assert "date >= '2024-01-01'" in sql and "act_symbol IN ('NVDA')" in sql and seen["cmd"][1] == "sql"
    assert len(df) == 2 and list(df.columns) == dolthub_options.COLS


def test_api_reader_one_day_windows():
    calls = []

    def get(url, params):
        calls.append(params["q"])
        lo = re.search(r"date >= '([\d-]+)'", params["q"]).group(1)
        hi = re.search(r"date <= '([\d-]+)'", params["q"]).group(1)
        return {"query_execution_status": "Success",
                "rows": [r for r in CHAIN if lo <= r["date"] <= hi and r["act_symbol"] == "NVDA"]}

    read = dolthub_options.api_reader(CFG, get, sleep=lambda s: None)
    df = read(["NVDA"], date(2024, 6, 7), date(2024, 6, 10))
    assert len(df) == 4 and len(calls) == 4               # one request per calendar day
    assert all("`option_chain`" in c for c in calls)


def test_small_table_halves_symbols_on_rowlimit():
    def get(url, params):
        syms = re.findall(r"'([A-Z]+)'", params["q"])
        if len(syms) > 2:
            return {"query_execution_status": "RowLimit", "query_execution_message": "", "rows": []}
        return {"query_execution_status": "Success", "rows": [{"act_symbol": s} for s in syms]}

    dolt = Dolt(CFG, "r", get, sleep=lambda s: None)
    rows = dolt.small_table("eps_history", ["A", "B", "C", "D", "E"])
    assert sorted(r["act_symbol"] for r in rows) == ["A", "B", "C", "D", "E"]


def test_earnings_join_and_surprise(tmp_path):
    tables = {
        "earnings_calendar": [{"act_symbol": "NVDA", "date": "2024-05-22", "when": "After market close"},
                              {"act_symbol": "NVDA", "date": "2024-08-28", "when": "After market close"},
                              {"act_symbol": "NVDA", "date": "2026-11-19", "when": "After market close"}],
        "eps_history": [{"act_symbol": "NVDA", "period_end_date": "2024-04-28", "reported": "6.12", "estimate": "5.59"},
                        {"act_symbol": "NVDA", "period_end_date": "2024-07-28", "reported": "0.68", "estimate": "0.64"}],
    }

    def get(url, params):
        table = re.search(r"FROM `(\w+)`", params["q"]).group(1)
        return {"query_execution_status": "Success", "rows": tables[table]}

    out = dolthub_earnings.run(CFG, tmp_path, get, only=["NVDA"], log=lambda *_: None, sleep=lambda s: None)
    assert out["results"]["NVDA"]["with_eps"] == 2
    df = pd.read_parquet(tmp_path / "store" / "earnings" / "NVDA.parquet")
    first = df.iloc[0]
    assert first["reported"] == 6.12 and first["surprise"] == pytest.approx(0.53)
    assert first["surprise_pct"] == pytest.approx(0.53 / 5.59 * 100)
    assert pd.isna(df.iloc[2]["reported"])                 # no period within the window: left null, not guessed


def _chain_with_bad(n_good, n_bad):
    good = [{**CHAIN[0], "strike": 100.0 + i} for i in range(n_good)]
    bad = [{**CHAIN[0], "strike": 500.0 + i, "expiration": "2024-06-01"} for i in range(n_bad)]   # expired before quote
    rows = good + bad

    def read(tickers, start, end):
        return pd.DataFrame([r for r in rows if str(start) <= r["date"] <= str(end)], columns=dolthub_options.COLS)
    return read


def test_options_few_impossible_rows_are_dropped_and_counted(tmp_path):
    cap = CFG["options_bad_row_max_pct"]
    n_good = int(100 / cap) * 2                       # bad share stays at half the limit
    logs = []
    out = dolthub_options.run(CFG, tmp_path, _chain_with_bad(n_good, 1), only=["NVDA"], log=logs.append,
                              today=date(2024, 12, 31))
    r = out["results"]["NVDA"]
    assert r["ok"] and r["bad_rows_dropped"] == 1
    assert any("dropped 1 rows" in m for m in logs)
    df = read_options(tmp_path / "store", "NVDA", CFG)
    assert validate(df) == [] and len(df) == n_good


def test_options_mostly_impossible_rows_fail_and_keep_the_old_store(tmp_path):
    dolthub_options.run(CFG, tmp_path, _chain_with_bad(4, 0), only=["NVDA"], log=lambda *_: None,
                        today=date(2024, 12, 31))
    import shutil
    shutil.rmtree(tmp_path / "raw")                   # fresh download with a broken source
    out = dolthub_options.run(CFG, tmp_path, _chain_with_bad(4, 4), only=["NVDA"], log=lambda *_: None,
                              today=date(2024, 12, 31))
    assert not out["results"]["NVDA"]["ok"] and "source looks broken" in out["results"]["NVDA"]["error"]
    assert len(read_options(tmp_path / "store", "NVDA", CFG)) == 4          # previous build untouched
