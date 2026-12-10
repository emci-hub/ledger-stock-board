"""Edge Method v2 chunk 2: labels by hand, null rules, no look-ahead (dial labels off)."""
import numpy as np
import pandas as pd
import pytest

from crowd_data.edge_v2 import labels as LB

from edge_v2_fixtures import cfg_on, chain, stock

FEE = 0.65 / 100


def toy():
    s = stock(n=3, closes=[100.0, 102.0, 101.0])
    spy = stock(n=3, closes=[200.0, 201.0, 202.0])
    d = s["date"]
    e = d[0] + pd.Timedelta(days=30)
    q = [  # date, type, bid, ask, delta
        (d[0], "C", 3.0, 3.2, 0.5), (d[1], "C", 4.0, 4.2, 0.6), (d[2], "C", 3.5, 3.7, 0.55),
        (d[0], "P", 2.8, 3.0, -0.5), (d[1], "P", 2.0, 2.2, -0.4), (d[2], "P", 2.2, 2.4, -0.45)]
    o = pd.DataFrame([{"date": a, "expiry": e, "strike": 100.0, "type": t, "bid": b, "ask": k, "iv": 0.3, "delta": dl}
                      for a, t, b, k, dl in q])
    return s, spy, o


def test_grid_is_every_h_spy_day():
    s = stock(n=30)
    g = LB.entry_grid(s["date"], 10, "2019-01-02")
    assert g == list(s["date"].iloc[[0, 10, 20]])


def test_delta_hedged_call_and_straddle_by_hand():
    cfg = cfg_on("labels")
    s, spy, o = toy()
    r = LB.ticker_labels("ABC", s, o, spy, [s["date"][0]], 2, cfg).iloc[0]
    hedge = -0.5 * 2 - 0.6 * -1                                       # short delta shares, daily rebalance: -0.4
    assert r["dh_ret_full"] == pytest.approx(((3.5 - FEE) + hedge - (3.2 + FEE)) / (3.2 + FEE) * 100)
    assert r["dh_ret_mid"] == pytest.approx(((3.6 - FEE) + hedge - (3.1 + FEE)) / (3.1 + FEE) * 100)
    assert r["dh_ret_half"] == pytest.approx(((3.55 - FEE) + hedge - (3.15 + FEE)) / (3.15 + FEE) * 100)
    assert r["straddle_ret_full"] == pytest.approx(((5.7 - 2 * FEE) - (6.2 + 2 * FEE)) / (6.2 + 2 * FEE) * 100)
    assert r["stock_ret"] == pytest.approx(1.0) and r["spy_ret"] == pytest.approx(1.0)
    assert r["excess_ret"] == pytest.approx(0.0, abs=1e-9)
    assert r["exit_date"] == s["date"][2] and r["null_reason"] is None


def test_missing_delta_or_exit_quote_is_null_never_zero():
    cfg = cfg_on("labels")
    s, spy, o = toy()
    o.loc[(o["date"] == s["date"][1]) & (o["type"] == "C"), "delta"] = np.nan
    r = LB.ticker_labels("ABC", s, o, spy, [s["date"][0]], 2, cfg).iloc[0]
    assert np.isnan(r["dh_ret_full"]) and r["null_reason"] == "missing delta"
    assert np.isfinite(r["straddle_ret_full"])                         # the straddle needs no delta
    s, spy, o = toy()
    o = o[~((o["date"] == s["date"][2]) & (o["type"] == "P"))]
    r = LB.ticker_labels("ABC", s, o, spy, [s["date"][0]], 2, cfg).iloc[0]
    assert np.isnan(r["straddle_ret_full"]) and r["null_reason"] == "no exit quote"


def test_split_inside_window_is_null():
    cfg = cfg_on("labels")
    s, spy, o = toy()
    s.loc[2, "close"] = 50.5                                            # 2-for-1: raw halves, adjusted does not
    r = LB.ticker_labels("ABC", s, o, spy, [s["date"][0]], 2, cfg).iloc[0]
    assert r["null_reason"] == "split inside window" and np.isnan(r["dh_ret_full"])


def test_triple_barrier_by_hand():
    base = list(100 * np.cumprod([1.01, 0.99] * 10 + [1.0]))           # 21 closes, daily vol ~1%
    up = np.array(base + [base[-1] * 1.05] * 5)
    lab, days, ret = LB.triple_barrier(up, 20, 5, 1.0)                  # barrier ~ 1% x sqrt(5) = 2.2%; +5% on day 1
    assert lab == 1 and days == 1 and ret == pytest.approx(5.0)
    flat = np.array(base + [base[-1]] * 5)
    assert LB.triple_barrier(flat, 20, 5, 1.0)[0] == 0
    assert np.isnan(LB.triple_barrier(flat, 5, 5, 1.0)[0])              # not 20 days of history yet


def test_no_look_ahead_labels_ignore_data_after_exit():
    cfg = cfg_on("labels")
    s = stock(n=120)
    spy = stock(n=120, seed=9)
    o = chain(s)
    grid = LB.entry_grid(s["date"], 10, s["date"][0])
    full = LB.ticker_labels("ABC", s, o, spy, grid, 10, cfg)
    row = full.dropna(subset=["dh_ret_full"]).iloc[3]
    cut = row["exit_date"]
    s2, spy2 = s[s["date"] <= cut], spy[spy["date"] <= cut]
    o2 = o[o["date"] <= cut]
    again = LB.ticker_labels("ABC", s2, o2, spy2, [row["entry_date"]], 10, cfg).iloc[0]
    for c in ("dh_ret_full", "straddle_ret_full", "excess_ret", "tb_label"):
        assert again[c] == pytest.approx(row[c], nan_ok=True)
    assert full["exit_date"].gt(full["entry_date"]).all()


def test_earnings_straddle_timing_and_skip_unknown():
    cfg = cfg_on("labels")
    cfg["edge_v2"]["labels"]["earnings_min_past"] = 1
    s = stock(n=80)
    o = chain(s, expiries_dte=(10, 20, 34))
    d = s["date"]
    earn = pd.DataFrame({"report_date": [d[10], d[30], d[50]],
                         "when": ["Before market open", "After market close", None]})
    rows, counts = LB.earnings_labels("ABC", s, o, earn, cfg)
    assert counts == {"events": 3, "unknown_timing": 1, "not_trading_day": 0, "used": 2}
    bmo, amc = rows.iloc[0], rows.iloc[1]
    assert bmo["entry_date"] == d[7] and bmo["exit_date"] == d[10]       # BMO: react on the report day
    assert amc["entry_date"] == d[27] and amc["exit_date"] == d[31]      # AMC: react the next trading day
    assert np.isnan(bmo["hist_move"]) and amc["hist_move"] == pytest.approx(bmo["event_move"])
    assert np.isfinite(amc["score_f2"]) and np.isfinite(amc["straddle_ret_full"])
