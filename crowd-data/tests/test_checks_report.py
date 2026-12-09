import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from crowd_data import checks
from crowd_data.config import load_config

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run_all  # noqa: E402

CFG = load_config()


def test_missing_trading_days_use_nyse_calendar():
    days = checks.trading_days(CFG, "2024-07-01", "2024-07-12")
    assert pd.Timestamp("2024-07-04") not in days            # Independence Day
    df = pd.DataFrame({"date": days.delete(2)})              # drop one real session
    s = checks.stock_check(df, CFG)
    assert s["missing_days"] == 1 and s["missing_pct"] == pytest.approx(100 / len(days), abs=0.01)


def options_frame(n_days=6):
    days = checks.trading_days(CFG, "2024-06-03", "2024-06-30")[:n_days]
    rows = []
    for i, d in enumerate(days):
        rows.append({"date": d, "expiry": pd.Timestamp("2024-07-19"), "strike": 100.0, "type": "C", "bid": 1.0, "ask": 1.1})  # stale
        rows.append({"date": d, "expiry": pd.Timestamp("2024-08-16"), "strike": 100.0, "type": "P", "bid": float(i), "ask": float(i) + 0.1})
    rows[1]["bid"], rows[1]["ask"] = 0.0, 0.1               # one bid=0
    rows[3]["bid"], rows[3]["ask"] = 2.0, 1.5               # one crossed
    return pd.DataFrame(rows)


def test_option_quality_flags(tmp_path):
    f = tmp_path / "2024.parquet"
    options_frame().to_parquet(f)
    o = checks.option_check([f], CFG, ("2019-01-01", "2025-12-01"))
    assert o["rows"] == 12 and o["days"] == 6 and o["expiries_per_day_median"] == 2
    assert o["bid0_pct"] == pytest.approx(100 / 12, abs=0.01)
    assert o["crossed_pct"] == pytest.approx(100 / 12, abs=0.01)
    assert o["stale_pct"] == pytest.approx(100 * 6 / 12, abs=0.01)   # the call never changes for 6 days


def test_holdout_not_counted_in_training_window(tmp_path):
    f = tmp_path / "2025.parquet"
    df = options_frame()
    df["date"] = checks.trading_days(CFG, CFG["training"]["holdout_start"], "2026-01-31")[:6].repeat(2).values
    df.to_parquet(f)
    assert checks.option_check([f], CFG, (CFG["training"]["window_start"], CFG["training"]["holdout_start"]))["days_in_training_window"] == 0


def test_run_all_report_end_to_end(tmp_path):
    cfg = load_config()
    cfg["tickers"] = {"etf_base": ["SPY"], "layers": {"L0": ["ANT"]}, "not_us_listed": ["Samsung"]}
    store = tmp_path / "store"
    (store / "stocks").mkdir(parents=True)
    old = checks.trading_days(cfg, "2017-01-03", "2025-11-28")
    pd.DataFrame({"date": old, "close": 1.0, "adj_close": 1.0}).to_parquet(store / "stocks" / "SPY.parquet")
    new = checks.trading_days(cfg, "2026-11-19", "2026-12-08")
    pd.DataFrame({"date": new, "close": 1.0, "adj_close": 1.0}).to_parquet(store / "stocks" / "ANT.parquet")
    od = store / "options" / "lambdaclass" / "SPY"
    od.mkdir(parents=True)
    win = checks.trading_days(cfg, "2019-01-02", "2025-11-28")
    pd.DataFrame({"date": win, "expiry": win + pd.Timedelta(days=30), "strike": 100.0, "type": "C",
                  "bid": range(len(win)), "ask": [x + 0.1 for x in range(len(win))]}).to_parquet(od / "all.parquet")

    path = run_all.check_and_report(cfg, tmp_path, date(2026, 12, 9))
    text = path.read_text(encoding="utf-8")
    tiers = pd.read_parquet(store / "tickers.parquet").set_index("ticker")
    assert tiers.loc["SPY", "tier"] == "FULL" and tiers.loc["ANT", "tier"] == "NEW"
    assert tiers.loc["ANT", "label"] == cfg["tiers"]["new_label"]
    assert "Samsung: not US-listed" in text and "## Flags" in text and "| SPY | lambdaclass |" in text
    assert len(pd.read_parquet(store / "tier_log.parquet")) == 2

    run_all.check_and_report(cfg, tmp_path, date(2026, 12, 10))
    assert len(pd.read_parquet(store / "tier_log.parquet")) == 2     # unchanged tiers: nothing new logged


def test_near_money_dial_ignores_far_strikes_with_no_bid(tmp_path):
    import copy
    f = tmp_path / "2024.parquet"
    d = pd.DataFrame({"date": pd.to_datetime(["2024-06-03"] * 4), "expiry": pd.to_datetime(["2024-07-19"] * 4),
                      "strike": [100.0, 102.0, 300.0, 20.0], "type": ["C", "C", "C", "P"],
                      "bid": [1.0, 0.8, 0.0, 0.0], "ask": [1.1, 0.9, 0.05, 0.05], "underlying_close": 100.0})
    d.to_parquet(f)
    off = copy.deepcopy(CFG)
    off["checks"]["quality_near_money_pct"] = None
    assert checks.option_check([f], off, ("2019-01-01", "2025-12-01"))["bid0_pct"] == 50.0   # dial off: all strikes
    cfg = copy.deepcopy(CFG)
    cfg["checks"]["quality_near_money_pct"] = 10
    o = checks.option_check([f], cfg, ("2019-01-01", "2025-12-01"))
    assert o["bid0_pct"] == 0.0 and o["quality_rows"] == 2 and o["rows"] == 4
