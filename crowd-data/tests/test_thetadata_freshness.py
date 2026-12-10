"""ThetaData free EOD adapter, solved IV, and the options freshness check (review rec 4)."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from crowd_data.clean_options import freshness, read_options
from crowd_data.pricing import bs_price, greeks, implied_vol
from crowd_data.sources import thetadata_options as td

from fixtures import all_strategies_cfg  # noqa: E402

CFG = all_strategies_cfg()


def test_implied_vol_round_trips_and_refuses_impossible_prices():
    p = bs_price(100, 105, 30 / 365, 0.42, "C")
    assert implied_vol(p, 100, 105, 30 / 365, "C") == pytest.approx(0.42, abs=1e-4)
    p = bs_price(100, 95, 30 / 365, 0.25, "P")
    assert implied_vol(p, 100, 95, 30 / 365, "P") == pytest.approx(0.25, abs=1e-4)
    assert np.isnan(implied_vol(1.0, 100, 90, 30 / 365, "C"))          # below intrinsic (10): no IV
    g = greeks(100, 100, 30 / 365, 0.3, "C")
    assert 0.5 < g["delta"] < 0.6 and g["theta_per_day"] < 0 and g["vega_per_point"] > 0


def terminal_csv(day: str, und=100.0):
    rows = ["symbol,expiration,strike,right,created,last_trade,open,high,low,close,volume,count,bid_size,"
            "bid_exchange,bid,bid_condition,ask_size,ask_exchange,ask,ask_condition"]
    for k in (95.0, 100.0, 105.0):
        for right in ("CALL", "PUT"):
            T = (pd.Timestamp("2024-03-31") - pd.Timestamp(day)).days / 365
            mid = float(bs_price(und, k, T, 0.3, right[0]))
            rows.append(f"SPY,2024-03-31,{k},{right},{day}T17:15:00.000,{day}T16:00:00.000,1,1,1,{mid:.2f},10,1,"
                        f"1,1,{mid - 0.05:.4f},0,1,1,{mid + 0.05:.4f},0")
    return "\n".join(rows) + "\n"


def stock_store(root, days):
    p = root / "store" / "stocks"
    p.mkdir(parents=True)
    pd.DataFrame({"date": pd.to_datetime(days), "close": 100.0, "adj_close": 100.0}).to_parquet(p / "SPY.parquet")


def test_run_pulls_windows_solves_iv_and_stays_out_of_reads_until_listed(tmp_path):
    cfg = {**CFG, "thetadata": {**CFG["thetadata"], "history_days": 2, "window_days": 1}}
    stock_store(tmp_path, ["2024-03-01", "2024-03-02", "2024-03-03"])
    calls = []

    def get(url, params):
        calls.append(params)
        d = params["start_date"]
        return terminal_csv(f"{d[:4]}-{d[4:6]}-{d[6:]}")
    out = td.run(cfg, tmp_path, get, ["SPY"], today=date(2024, 3, 3), sleep=lambda s: None, log=lambda m: None)
    assert out["results"]["SPY"]["ok"] and len(calls) == 3
    assert {"expiration", "max_dte", "strike_range"} <= set(calls[0]) and calls[0]["expiration"] == "*"
    store = tmp_path / "store"
    assert read_options(store, "SPY", cfg).empty                       # not in the priority list: never read
    on = {**cfg, "options_schema_source_priority": cfg["options_schema_source_priority"] + [td.SOURCE]}
    o = read_options(store, "SPY", on)
    assert len(o) == 18 and o["iv"].notna().all()
    assert o["iv"].sub(0.3).abs().max() < 0.01                         # IV solved back from the mid


def test_empty_answer_is_skipped_not_failed(tmp_path):
    out = td.run(CFG, tmp_path, lambda u, p: "", ["IWM"], today=date(2024, 3, 3), sleep=lambda s: None,
                 log=lambda m: None)
    assert out["results"]["IWM"] == {"ok": True, "skipped": True}


def test_freshness_flags_stale_and_missing(tmp_path):
    d = tmp_path / "store" / "options" / "lambdaclass" / "QQQ"
    d.mkdir(parents=True)
    pd.DataFrame({"date": pd.to_datetime(["2025-06-30"])}).to_parquet(d / "2025.parquet")
    rows = {r["ticker"]: r for r in freshness(tmp_path / "store", ["QQQ", "IWM"], CFG["freshness"]["max_age_days"],
                                              today="2026-12-10")}
    assert rows["QQQ"]["status"] == "STALE" and rows["QQQ"]["last"] == "2025-06-30"
    assert rows["IWM"]["status"] == "MISSING"
