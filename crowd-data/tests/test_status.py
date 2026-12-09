import json

import pandas as pd

from crowd_data.status import report


def test_status_shows_finished_and_in_progress_years(tmp_path):
    raw = tmp_path / "raw" / "dolthub_stocks"
    raw.mkdir(parents=True)
    pd.DataFrame({"a": [1]}).to_parquet(raw / "ohlcv_2017.parquet")
    (raw / "ohlcv_2017.json").write_text(json.dumps({"tickers": ["X"]}))
    pd.DataFrame({"a": [1]}).to_parquet(raw / "ohlcv_2018.partial.parquet")
    (raw / "ohlcv_2018.partial.json").write_text(json.dumps({"tickers": ["X"], "through": "2018-03-04"}))
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    out = report(tmp_path)
    assert "1 finished (ohlcv_2017)" in out
    assert "ohlcv_2018 through 2018-03-04" in out
    assert "store/stocks: 0 tickers" in out and "store/options: none yet" in out


def test_status_on_empty_folder(tmp_path):
    assert "nothing downloaded yet" in report(tmp_path)
