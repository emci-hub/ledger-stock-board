import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data import macro_split as MS

CFG = load_config()
CPI, FOMC = pd.Timestamp("2025-12-10"), pd.Timestamp("2025-12-10")   # replaced below by real calendar dates


def _calendar():
    from crowd_data import options_gauges as OG
    from pathlib import Path
    import crowd_data
    return OG.macro_dates(Path(crowd_data.__file__).resolve().parent.parent / "calendars" / "macro_us.csv")


def world(root, ticker="NVDA", ask_in=2.0, bid_cpi=3.0, bid_fomc=1.0):
    cal = _calendar()
    cpi = cal["CPI"][-1]
    fomc = [d for d in cal["FOMC"] if abs((d - cpi).days) > 5][-1]       # the last two can sit a day apart (2026-12-09 and 12-10), which would mix the two events' bids
    days = pd.bdate_range(end=max(cpi, fomc) + pd.Timedelta(days=8), periods=150)
    (root / "store" / "stocks").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": days, "close": 100.0}).to_parquet(root / "store" / "stocks" / "SPY.parquet", index=False)
    sess = pd.DatetimeIndex(days)
    rows, ivs = [], []
    for i, d in enumerate(days):
        iv = 0.20 if d >= cpi - pd.Timedelta(days=10) else 0.30 + 0.10 * np.sin(i)        # IV is at the low of its range around the events: cheap IV Rank
        ivs.append({"date": d, "iv30": iv, "source": "dolthub_options", "method": "cm30_v1", "dte_lo": 24.0, "dte_hi": 38.0, "pulled_at": None})
        bid = 1.9
        if d == cpi:
            bid = bid_cpi
        if d == sess[sess.get_loc(fomc) + 1]:
            bid = bid_fomc
        for ty in ("C", "P"):
            rows.append({"date": d, "expiry": d + pd.Timedelta(days=30), "strike": 100.0, "type": ty, "bid": bid if ty == "C" else 1.0, "ask": ask_in if ty == "C" else 1.2,
                         "underlying_close": 100.0, "dte": 30, "iv": iv})
        # the same contract (expiry fixed) is looked up on the exit day, so keep one expiry for all days
    df = pd.DataFrame(rows)
    df["expiry"] = days[-1] + pd.Timedelta(days=30)
    df["dte"] = (df["expiry"] - df["date"]).dt.days
    from crowd_data import iv30 as IV
    IV.write(root, ticker, pd.DataFrame(ivs))                             # the 6m IV Rank reads the iv30 store (one formula), so the fixture stores its iv30 days directly
    out = root / "store" / "options" / "yahoo_chain" / ticker
    out.mkdir(parents=True, exist_ok=True)
    for y, g in df.groupby(df["date"].dt.year):
        g.to_parquet(out / f"{y}.parquet", index=False)
    return cpi, fomc, days


def _row(res_split_obs, ty, ev):
    o = res_split_obs
    return o[(o["type"] == ty) & (o["event"] == str(ev.date()))].iloc[0]


def _obs(root):
    return pd.read_parquet(root / CFG["options_gauges"]["macro_split"]["out_file"])


def test_cpi_and_fomc_are_measured_apart_and_never_pooled(tmp_path):
    cpi, fomc, days = world(tmp_path)
    res = MS.run(tmp_path, CFG, days[-1], tickers=["NVDA"])
    s = res["split"]
    assert set(s) == {"CPI", "FOMC"} and res["paper_only"] is True
    o = _obs(tmp_path)
    assert _row(o, "CPI", cpi)["return_pct"] == pytest.approx(50.0) and _row(o, "FOMC", fomc)["return_pct"] == pytest.approx(-50.0)     # (3-2)/2 and (1-2)/2
    assert s["CPI"]["all_calls"]["n"] == int((o["type"] == "CPI").sum()) and s["FOMC"]["all_calls"]["n"] == int((o["type"] == "FOMC").sum())
    assert s["CPI"]["all_calls"]["small_sample"] and s["CPI"]["all_calls"]["rating"] == "THIN"
    assert s["CPI"]["all_calls"]["mean_return_pct"] != s["FOMC"]["all_calls"]["mean_return_pct"]
    assert set(s["CPI"]) == {"cheap_ivr_calls", "all_calls", "rank_unknown"} and "pooled" not in " ".join(s)         # no combined row exists


def test_cheap_ivr_subset_uses_the_rank_at_entry_and_unknown_rank_is_not_called_cheap(tmp_path):
    cpi, fomc, days = world(tmp_path)
    MS.run(tmp_path, CFG, days[-1], tickers=["NVDA"])
    o = _obs(tmp_path)
    r = _row(o, "CPI", cpi)
    assert r["cheap"] == True and r["iv_rank"] < 30                      # noqa: E712
    first = o.sort_values("event").iloc[0]
    assert first["cheap"] is None or pd.isna(first["cheap"]) or first["iv_rank"] is not None      # rank unknown (too little history) stays unknown, never "cheap"
    assert o[o["iv_rank"].isna()]["cheap"].isna().all()


def test_fomc_exits_on_the_next_session_and_cpi_on_its_own_day(tmp_path):
    cpi, fomc, days = world(tmp_path)
    MS.run(tmp_path, CFG, days[-1], tickers=["NVDA"])
    o = _obs(tmp_path)
    s = pd.DatetimeIndex(days)
    assert _row(o, "CPI", cpi)["exit"] == str(cpi.date()) and _row(o, "CPI", cpi)["entry"] == str(s[s.get_loc(cpi) - 1].date())
    assert _row(o, "FOMC", fomc)["exit"] == str(s[s.get_loc(fomc) + 1].date())


def test_future_events_are_skipped_not_filled_and_graded_rows_are_kept(tmp_path):
    cpi, fomc, days = world(tmp_path)
    early = MS.run(tmp_path, CFG, cpi - pd.Timedelta(days=3), tickers=["NVDA"])
    assert (pd.to_datetime(_obs(tmp_path)["event"]) <= cpi - pd.Timedelta(days=3)).all()          # nothing after "today" is graded
    first = MS.run(tmp_path, CFG, days[-1], tickers=["NVDA"])
    again = MS.run(tmp_path, CFG, days[-1], tickers=["NVDA"])
    assert first["total"] > early["total"] and again["added"] == 0 and again["total"] == first["total"]


def test_no_readings_means_no_rows_and_no_made_up_numbers(tmp_path):
    cpi, fomc, days = world(tmp_path)
    res = MS.run(tmp_path, CFG, days[-1], tickers=["AMD"])                                        # no chains stored for AMD
    assert res["total"] == 0 and "mean_return_pct" not in res["split"]["CPI"]["all_calls"]
