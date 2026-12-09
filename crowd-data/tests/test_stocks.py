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
    """Answers the SQL the client sends from in-memory tables, honouring LIMIT and date paging."""

    def __init__(self, tables):
        self.tables, self.calls = tables, []

    def __call__(self, url, params):
        sql = params["q"]
        self.calls.append(sql)
        table = re.search(r"FROM `(\w+)`", sql).group(1)
        sym = re.search(r"act_symbol = '([^']+)'", sql).group(1)
        rows = [r for r in self.tables.get(table, []) if r["act_symbol"] == sym]
        if m := re.search(r"date >= '([\d-]+)'", sql):
            rows = [r for r in rows if r["date"] >= m.group(1)]
        if m := re.search(r"date > '([\d-]+)'", sql):
            rows = [r for r in rows if r["date"] > m.group(1)]
        if "ORDER BY date" in sql:
            rows = sorted(rows, key=lambda r: r["date"])
        if m := re.search(r"LIMIT (\d+)", sql):
            rows = rows[: int(m.group(1))]
        return {"query_execution_status": "Success", "rows": rows}


def test_paging_gets_every_row():
    cfg = load_config()
    cfg["dolthub"]["page_rows"] = 3
    many = [{"date": f"2024-01-{d:02d}", "act_symbol": "X", "close": "1"} for d in range(1, 11)]
    dolt = Dolt(cfg, "r", FakeDolt({"ohlcv": many}), sleep=lambda s: None)
    rows = dolt.paged_by_date("ohlcv", "X", "2017-01-01")
    assert [r["date"] for r in rows] == [r["date"] for r in many]
    assert dolt.calls == 4


def test_incomplete_query_fails_loudly():
    dolt = Dolt(CFG, "r", lambda u, p: {"query_execution_status": "RowLimit", "rows": []}, sleep=lambda s: None)
    with pytest.raises(IOError, match="RowLimit"):
        dolt.query("SELECT 1")


def test_stocks_run_end_to_end(tmp_path):
    fake = FakeDolt({"ohlcv": NVDA_OHLCV, "split": NVDA_SPLITS, "dividend": []})
    out = dolthub_stocks.run(CFG, tmp_path, fake, only=["NVDA", "NOPE"], log=lambda *_: None, sleep=lambda s: None)
    assert out["results"]["NVDA"]["ok"] and not out["results"]["NOPE"]["ok"]   # missing ticker logged, run continues
    df = pd.read_parquet(tmp_path / "store" / "stocks" / "NVDA.parquet")
    assert {"close", "adj_close", "split_factor", "div_factor", "ticker", "source"} <= set(df.columns)
    assert (tmp_path / "raw" / "dolthub_stocks" / "NVDA" / "split.parquet").exists()


def test_crosscheck_flags_gaps():
    df, _ = adjust(*frames())
    good = lambda t, dates: pd.Series(df.set_index("date")["adj_close"].reindex(dates).values, index=dates)
    rows = check_ticker(df, "NVDA", [("ref", good)], CFG)
    assert rows and not any(r["flag"] for r in rows)
    off = lambda t, dates: good(t, dates) * (1 + 2 * CFG["crosscheck"]["max_gap_pct"] / 100)
    assert all(r["flag"] for r in check_ticker(df, "NVDA", [("ref", off)], CFG))
    empty = lambda t, dates: pd.Series(dtype=float)
    assert check_ticker(df, "NVDA", [("none", empty)], CFG)[0]["reference_name"] == "none"
