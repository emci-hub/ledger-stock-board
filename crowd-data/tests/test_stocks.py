import re

import pandas as pd
import pytest

from crowd_data.adjust import adjust
from crowd_data.config import load_config
from crowd_data.crosscheck import check_ticker
from crowd_data.dolthub import Dolt
from crowd_data.sources import dolthub_stocks

CFG = load_config()

# Real DoltHub rows (checked 2026-12-09): NVDA raw closes around the 10:1 split, and its split table.
NVDA_OHLCV = [
    {"date": "2021-07-19", "act_symbol": "NVDA", "open": "750.0", "high": "760.0", "low": "740.0", "close": "755.0", "volume": "1000"},
    {"date": "2021-07-20", "act_symbol": "NVDA", "open": "188.0", "high": "190.0", "low": "186.0", "close": "189.0", "volume": "4000"},
    {"date": "2024-06-07", "act_symbol": "NVDA", "open": "1197.7000", "high": "1216.9171", "low": "1180.2200", "close": "1208.8800", "volume": "40552650"},
    {"date": "2024-06-10", "act_symbol": "NVDA", "open": "120.37", "high": "123.10", "low": "117.01", "close": "121.79", "volume": "314162700"},
]
NVDA_SPLITS = [
    {"act_symbol": "NVDA", "ex_date": "2021-07-20", "to_factor": "4.00000", "for_factor": "1.00000"},
    {"act_symbol": "NVDA", "ex_date": "2024-06-10", "to_factor": "10.00000", "for_factor": "1.00000"},
]


def frames(divs=()):
    return (pd.DataFrame(NVDA_OHLCV), pd.DataFrame(NVDA_SPLITS),
            pd.DataFrame(list(divs), columns=["act_symbol", "ex_date", "amount"]))


def test_nvda_10_for_1_split_lines_up():
    df, notes = adjust(*frames())
    by = df.set_index("date")
    pre, post = by.loc["2024-06-07"], by.loc["2024-06-10"]
    assert pre["close"] == 1208.88 and post["close"] == 121.79              # raw kept
    assert pre["adj_close"] == pytest.approx(120.888)                       # 1208.88 / 10
    assert post["adj_close"] == pytest.approx(121.79)
    assert abs(post["adj_close"] / pre["adj_close"] - 1) * 100 < CFG["crosscheck"]["max_gap_pct"]
    assert pre["adj_volume"] == pytest.approx(40552650 * 10)
    assert notes == []


def test_both_nvda_splits_compound():
    df, _ = adjust(*frames())
    by = df.set_index("date")
    assert by.loc["2021-07-19", "split_factor"] == pytest.approx(1 / 40)    # 4:1 then 10:1
    assert by.loc["2021-07-20", "split_factor"] == pytest.approx(1 / 10)
    assert by.loc["2024-06-10", "split_factor"] == pytest.approx(1.0)


def test_dividend_factor_uses_prior_raw_close():
    div = [{"act_symbol": "NVDA", "ex_date": "2024-06-10", "amount": "0.01"},       # same day as split: skipped
           {"act_symbol": "NVDA", "ex_date": "2024-06-08", "amount": "0.04"}]
    df, notes = adjust(*frames(div))
    by = df.set_index("date")
    assert by.loc["2024-06-07", "div_factor"] == pytest.approx(1 - 0.04 / 1208.88)
    assert by.loc["2024-06-10", "div_factor"] == 1.0
    assert any("same day" in n for n in notes)
    assert by.loc["2024-06-07", "adj_close"] == pytest.approx(120.888 * (1 - 0.04 / 1208.88))


class FakeDolt:
    """Answers the client's SQL from in-memory tables: date window + IN list, like the real keyed table.
    Returns RowLimit when a result is over `cap` rows, and refuses symbol-only scans on ohlcv."""

    def __init__(self, tables, cap=1000):
        self.tables, self.cap, self.calls = tables, cap, []

    def __call__(self, url, params):
        sql = params["q"]
        self.calls.append(sql)
        table = re.search(r"FROM `(\w+)`", sql).group(1)
        syms = re.findall(r"'([A-Z.]+)'", sql.split("IN (")[1]) if "IN (" in sql else []
        rows = [r for r in self.tables.get(table, []) if r["act_symbol"] in syms]
        if table == "ohlcv":
            lo = re.search(r"date >= '([\d-]+)'", sql)
            hi = re.search(r"date <= '([\d-]+)'", sql)
            if not (lo and hi):
                return {"query_execution_status": "Error", "query_execution_message": "context deadline exceeded"}
            rows = [r for r in rows if lo.group(1) <= r["date"] <= hi.group(1)]
        if len(rows) > self.cap:
            return {"query_execution_status": "RowLimit", "query_execution_message": "too many rows", "rows": rows[: self.cap]}
        return {"query_execution_status": "Success", "rows": rows}


def test_window_halves_when_too_big():
    cfg = load_config()
    cfg["dolthub"]["window_days"] = 16
    many = [{"date": f"2024-01-{d:02d}", "act_symbol": "X", "close": "1"} for d in range(1, 17)]
    fake = FakeDolt({"ohlcv": many}, cap=3)
    dolt = Dolt(cfg, "r", fake, sleep=lambda s: None)
    from datetime import date
    rows = dolt.range("ohlcv", ["X"], date(2024, 1, 1), date(2024, 1, 16))
    assert sorted(r["date"] for r in rows) == [r["date"] for r in many]
    assert all("date >=" in c for c in fake.calls)       # never a symbol-only scan


def test_timeout_message_is_treated_as_too_big():
    from crowd_data.dolthub import QueryTooBig
    dolt = Dolt(CFG, "r", lambda u, p: {"query_execution_status": "Error",
                                       "query_execution_message": "context deadline exceeded"}, sleep=lambda s: None)
    with pytest.raises(QueryTooBig):
        dolt.query("SELECT 1")


def test_other_failures_fail_loudly():
    dolt = Dolt(CFG, "r", lambda u, p: {"query_execution_status": "Error", "query_execution_message": "syntax"},
                sleep=lambda s: None)
    with pytest.raises(IOError, match="syntax"):
        dolt.query("SELECT 1")


def test_stocks_run_end_to_end_and_resumes(tmp_path):
    from datetime import date
    fake = FakeDolt({"ohlcv": NVDA_OHLCV, "split": NVDA_SPLITS, "dividend": []})
    kw = dict(log=lambda *_: None, sleep=lambda s: None, today=date(2024, 6, 30))
    out = dolthub_stocks.run(CFG, tmp_path, fake, only=["NVDA", "NOPE"], **kw)
    assert out["results"]["NVDA"]["ok"] and not out["results"]["NOPE"]["ok"]   # missing ticker logged, run continues
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "NVDA.parquet")
    assert {"close", "adj_close", "split_factor", "div_factor", "ticker", "source"} <= set(df.columns)
    assert df.set_index("date").loc["2024-06-07", "adj_close"] == pytest.approx(120.888)
    assert (tmp_path / "raw" / "dolthub_stocks" / "ohlcv_2021.parquet").exists()

    first = len(fake.calls)
    dolthub_stocks.run(CFG, tmp_path, fake, only=["NVDA", "NOPE"], **kw)
    ohlcv_again = [c for c in fake.calls[first:] if "`ohlcv`" in c]
    assert ohlcv_again and all("2024-" in c for c in ohlcv_again)               # finished past years skipped


def test_crosscheck_flags_gaps():
    df, _ = adjust(*frames())
    good = lambda t, dates: pd.Series(df.set_index("date")["adj_close"].reindex(dates).values, index=dates)
    rows = check_ticker(df, "NVDA", [("ref", good)], CFG)
    assert rows and not any(r["flag"] for r in rows)
    off = lambda t, dates: good(t, dates) * (1 + 2 * CFG["crosscheck"]["max_gap_pct"] / 100)
    assert all(r["flag"] for r in check_ticker(df, "NVDA", [("ref", off)], CFG))
    empty = lambda t, dates: pd.Series(dtype=float)
    assert check_ticker(df, "NVDA", [("none", empty)], CFG)[0]["reference_name"] == "none"


def test_stopped_year_resumes_from_last_week(tmp_path):
    """A run killed mid-year keeps its finished weeks and restarts after the last one."""
    from datetime import date
    rows = [{"date": f"2024-0{m}-{d:02d}", "act_symbol": "X", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}
            for m in (1, 2, 3) for d in (3, 17)]

    class Dies(FakeDolt):
        def __call__(self, url, params):
            if "2024-02-" in params["q"] and self.die:
                raise IOError("network gone")
            return super().__call__(url, params)

    fake = Dies({"ohlcv": rows})
    fake.die = True
    dolt = Dolt(CFG, "r", fake, sleep=lambda s: None)
    raw = tmp_path / "raw"
    with pytest.raises(IOError):
        dolthub_stocks.fetch_ohlcv(dolt, ["X"], date(2024, 1, 1), date(2024, 3, 31), raw, lambda *_: None)
    assert (raw / "ohlcv_2024.partial.json").exists()

    fake.die, logs = False, []
    first = len(fake.calls)
    df = dolthub_stocks.fetch_ohlcv(dolt, ["X"], date(2024, 1, 1), date(2024, 3, 31), raw, logs.append)
    assert len(df) == len(rows)                                         # nothing lost, nothing doubled
    again = [re.search(r"date >= '([\d-]+)'", c).group(1) for c in fake.calls[first:]]
    assert again and min(again) > "2024-01-03"                         # finished weeks not asked again
    assert any("resuming" in m for m in logs) and any("through" in m for m in logs)
    assert not (raw / "ohlcv_2024.partial.json").exists()               # checkpoint cleared once the year is done


def fake_dolt_cli(tables):
    """Stands in for `dolt sql -r csv -q ...` run inside a clone folder."""
    import csv as _csv
    import io as _io
    from types import SimpleNamespace
    fake = FakeDolt(tables, cap=10**9)

    def run(cmd, cwd=None, capture_output=True, text=True):
        assert cmd[1:4] == ["sql", "-r", "csv"] and cwd == "clone"
        body = fake("local", {"q": cmd[-1]})
        rows = body.get("rows", [])
        buf = _io.StringIO()
        if rows:
            w = _csv.DictWriter(buf, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        return SimpleNamespace(returncode=0, stdout=buf.getvalue(), stderr="")
    run.fake = fake
    return run


def test_local_clone_reads_a_year_per_query_and_resumes_checkpoint(tmp_path):
    from datetime import date
    from crowd_data.dolthub import local_json
    rows = [{"date": f"2024-{m:02d}-15", "act_symbol": "X", "open": "1", "high": "1", "low": "1", "close": "1",
             "volume": ""} for m in range(1, 13)]
    run = fake_dolt_cli({"ohlcv": rows, "split": [], "dividend": []})
    get = local_json(CFG, "clone", run=run)
    raw = tmp_path / "raw" / "dolthub_stocks"
    raw.mkdir(parents=True)
    dolthub_stocks._save_partial(raw, 2024, ["X"], rows[:3], date(2024, 3, 31))   # an earlier API run got to March
    out = dolthub_stocks.run(CFG, tmp_path, get, only=["X"], log=lambda *_: None, today=date(2024, 12, 31))
    assert out["results"]["X"]["ok"] and out["results"]["X"]["rows"] == 12            # nothing lost or doubled
    ohlcv = [c for c in run.fake.calls if "`ohlcv`" in c and "2024-" in c]
    assert len(ohlcv) == 1 and "date >= '2024-04-01'" in ohlcv[0]                     # one query, resumed after March
    assert all(c.count("-01-01'") == 1 for c in run.fake.calls if "`ohlcv`" in c and "2024-" not in c)  # a year a query
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "X.parquet")
    assert df["volume"].isna().all()                                                   # blank stays null, never 0


def test_local_clone_error_is_reported_not_hidden():
    from types import SimpleNamespace
    from crowd_data.dolthub import local_json
    bad = lambda *a, **k: SimpleNamespace(returncode=1, stdout="", stderr="database not found")
    dolt = Dolt(CFG, "r", local_json(CFG, "clone", run=bad), sleep=lambda s: None)
    with pytest.raises(IOError, match="database not found"):
        dolt.query("SELECT 1")
