"""iv30: the one constant-maturity 30-day ATM IV, the 6m IV Rank ruler, the daily pull's retries and health check, Contract Reference. Golden numbers first."""
import numpy as np
import pandas as pd
import pytest

from crowd_data import contract_ref as CR
from crowd_data import iv30 as IV
from crowd_data.config import load_config

CFG = load_config()
S = CFG["iv30"]
DAY = pd.Timestamp("2026-12-18")


def chain(expiries: dict, spot=100.0, bid_ask=True):
    """expiries: {dte: iv}. One at-the-money call and put per expiry, with a tight real quote."""
    rows = []
    for dte, iv in expiries.items():
        for ty in ("C", "P"):
            r = {"expiry": DAY + pd.Timedelta(days=dte), "strike": 100.0, "type": ty, "iv": iv, "dte": dte, "underlying_close": spot}
            if bid_ask:
                r.update({"bid": 4.9, "ask": 5.1})
            rows.append(r)
    return pd.DataFrame(rows)


def test_variance_interpolation_between_the_two_expiries_around_30_days():
    r = IV.iv30_one_day(chain({24: 0.40, 38: 0.50}), 100.0, S)
    t1, t2, tt = 24 / 365, 38 / 365, 30 / 365
    w = 0.40 ** 2 * t1 + (0.50 ** 2 * t2 - 0.40 ** 2 * t1) * (tt - t1) / (t2 - t1)
    assert r["iv30"] == pytest.approx(np.sqrt(w / tt), abs=1e-5)
    assert (r["dte_lo"], r["dte_hi"]) == (24.0, 38.0)


def test_an_exact_30_day_expiry_is_used_as_it_is():
    assert IV.iv30_one_day(chain({30: 0.42, 24: 0.4, 38: 0.5}), 100.0, S)["iv30"] == 0.42


def test_flat_term_structure_never_jumps_when_the_nearest_expiry_rolls():
    """Day 1 the expiries sit at 26 and 40 days, day 2 (one expiry rolled off) at 33 and 47 days... flat 40% vol must read 40% both days."""
    a = IV.iv30_one_day(chain({26: 0.40, 40: 0.40}), 100.0, S)["iv30"]
    b = IV.iv30_one_day(chain({22: 0.40, 36: 0.40}), 100.0, S)["iv30"]
    assert a == pytest.approx(0.40, abs=1e-4) and b == pytest.approx(0.40, abs=1e-4)


def test_one_sided_or_out_of_window_is_a_blank_day_never_a_guess():
    assert IV.iv30_one_day(chain({24: 0.40, 28: 0.41}), 100.0, S) is None        # nothing above 30
    assert IV.iv30_one_day(chain({12: 0.40, 40: 0.41}), 100.0, S) is None        # 12 is outside 21..45, so no lower side
    assert IV.iv30_one_day(chain({24: 0.40, 52: 0.41}), 100.0, S) is None        # 52 is outside the window
    assert IV.iv30_one_day(chain({24: 0.40, 38: 0.50}), None, S) is None
    assert IV.iv30_one_day(pd.DataFrame(), 100.0, S) is None


def test_crossed_wide_or_zero_bid_quotes_reject_that_expiry():
    bad = chain({24: 0.40, 38: 0.50})
    bad.loc[bad["dte"] == 38, ["bid", "ask"]] = [5.2, 5.0]                       # crossed
    assert IV.iv30_one_day(bad, 100.0, S) is None
    wide = chain({24: 0.40, 38: 0.50})
    wide.loc[wide["dte"] == 24, ["bid", "ask"]] = [2.0, 4.0]                     # (4-2)/3 = 66% > 50%
    assert IV.iv30_one_day(wide, 100.0, S) is None
    zero = chain({24: 0.40, 38: 0.50})
    zero.loc[zero["dte"] == 24, "bid"] = 0.0
    assert IV.iv30_one_day(zero, 100.0, S) is None
    assert IV.quote_ok(np.nan, np.nan, S) is True                                # a source with no bid/ask passes on IV alone
    assert IV.quote_ok(5.0, np.nan, S) is False


def test_ruler_flags_and_window_are_exactly_60_and_130():
    def g(n):
        return IV.rank_gauge(pd.Series(np.linspace(0.3, 0.5, n), index=pd.bdate_range(end="2026-12-18", periods=n)), S)
    assert g(59)["flag"] == "fallback" and g(59)["available"] is False
    assert g(60)["flag"] == "warming" and g(60)["available"] is True and g(60)["n_days"] == 60
    assert g(129)["flag"] == "warming" and "129 of 130" in g(129)["note"]
    assert g(130)["flag"] == "full" and "note" not in g(130)
    assert g(300)["n_days"] == 130                                               # the same 130-day ruler for every name


def test_rank_is_low_to_high_of_the_last_130_days_only():
    idx = pd.bdate_range(end="2026-12-18", periods=200)
    v = np.full(200, 0.40)
    v[:50] = 1.0                                                                  # an old spike outside the 130-day ruler must not count
    v[-100] = 0.20
    v[-1] = 0.30
    g = IV.rank_gauge(pd.Series(v, index=idx), S)
    assert g["high"] == 0.40 and g["low"] == 0.20 and g["rank"] == 50.0


def test_swings_fallback_compares_iv30_with_real_30_day_swings():
    rng = np.random.default_rng(1)
    closes = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.02, 60)))
    g = IV.swings_gauge(0.60, closes, S)
    rv = IV.realized_vol(closes, 30)
    assert g["available"] and g["ratio"] == pytest.approx(0.60 / rv, abs=0.01) and g["words"] in ("Cheap", "Fair", "Expensive")
    assert IV.swings_gauge(None, closes, S) == {"available": False} and IV.swings_gauge(0.5, closes.iloc[:10], S) == {"available": False}


def test_store_priority_dolthub_wins_and_yahoo_close_replaces_only_midday(tmp_path):
    row = {"iv30": 0.5, "dte_lo": 24.0, "dte_hi": 38.0}
    IV.upsert_day(tmp_path, "NVDA", DAY, row, "yahoo_chain")
    IV.upsert_day(tmp_path, "NVDA", DAY, {**row, "iv30": 0.45}, "yahoo_close", "t")
    assert IV.load(tmp_path, "NVDA")["iv30"].tolist() == [0.45] and IV.load(tmp_path, "NVDA")["source"].tolist() == ["yahoo_close"]
    IV.upsert_day(tmp_path, "AMD", DAY, row, "dolthub_options")
    IV.upsert_day(tmp_path, "AMD", DAY, {**row, "iv30": 0.9}, "yahoo_close", "t")      # end-of-day DoltHub keeps the day
    assert IV.load(tmp_path, "AMD")["iv30"].tolist() == [0.5]


def _fetcher(fail_times: dict, calls: list):
    def f(t):
        calls.append(t)
        if fail_times.get(t, 0) > 0:
            fail_times[t] -= 1
            raise RuntimeError("yahoo said no")
        e = chain({24: 0.40, 38: 0.50}).drop(columns=["dte", "underlying_close"])
        e["expiry"] = pd.to_datetime(e["expiry"])
        return 100.0, e
    return f


def test_failed_tickers_are_retried_and_a_still_missing_one_is_named():
    names = ["NVDA", "AMD", "TSM"]
    calls, waits = [], []
    out = IV.pull_with_retries(names, _fetcher({"AMD": 1, "TSM": 99}, calls), S, DAY, sleep=waits.append, gap_seconds=0)
    h = IV.health(names, out["results"], DAY, out["passes"])
    assert out["passes"] == 1 + S["close_pull"]["retries"] and calls.count("AMD") == 2 and calls.count("TSM") == 4 and calls.count("NVDA") == 1
    assert h["ok"] == 2 and list(h["missing"]) == ["TSM"] and h["all_ok"] is False and "yahoo said no" in h["missing"]["TSM"]
    assert S["close_pull"]["retry_gap_seconds"] in waits


def test_blank_is_reported_not_retried_and_a_clean_run_is_all_ok():
    def f(t):
        e = chain({12: 0.4, 40: 0.4}).drop(columns=["dte", "underlying_close"]); e["expiry"] = pd.to_datetime(e["expiry"]); return 100.0, e
    out = IV.pull_with_retries(["MRVL"], f, S, DAY, sleep=lambda s: None, gap_seconds=0)
    h = IV.health(["MRVL"], out["results"], DAY, out["passes"])
    assert out["passes"] == 1 and "MRVL" in h["blank"] and h["all_ok"] is False
    ok = IV.pull_with_retries(["NVDA"], _fetcher({}, []), S, DAY, sleep=lambda s: None, gap_seconds=0)
    assert IV.health(["NVDA"], ok["results"], DAY, ok["passes"])["all_ok"] is True


def test_health_names_every_missing_one_of_the_42():
    from crowd_data import universe
    names = sorted(universe.shown(CFG) | set(S["extra_names"]))
    assert len(names) == 42 and {"SPY", "QQQ", "IWM"} <= set(names)
    h = IV.health(names, {t: ("ok", {"iv30": 0.4}) for t in names if t not in ("QQQ", "ASML")}, DAY, 1)
    assert sorted(h["missing"]) == ["ASML", "QQQ"] and h["expected"] == 42 and h["ok"] == 40


def test_rebuild_marks_mrvl_style_partial_and_vrt_style_full(tmp_path):
    """122 chain days = warming with its exact count; 182 = full at once (130 is the ruler, more days do not matter)."""
    def put(t, n):
        d = tmp_path / "store" / "options" / "dolthub_options" / t
        d.mkdir(parents=True)
        days = pd.bdate_range(end="2026-12-17", periods=n)
        frames = []
        for day in days:
            c = chain({24: 0.40 + 0.01 * (day.day % 7), 38: 0.50}); c["date"] = day; c["expiry"] = day + pd.to_timedelta(c["dte"], unit="D"); frames.append(c)
        pd.concat(frames, ignore_index=True).assign(date=lambda x: pd.to_datetime(x["date"])).to_parquet(d / "2026.parquet", index=False)
    put("MRVL", 122); put("VRT", 182)
    m, v = IV.rebuild(tmp_path, "MRVL", S), IV.rebuild(tmp_path, "VRT", S)
    assert m["iv30_days"] == 122 and m["flag"] == "warming" and v["iv30_days"] == 182 and v["flag"] == "full" and m["blank_days"] == 0
    g = IV.gauge_for(IV.load(tmp_path, "MRVL"), None, S)
    assert g["flag"] == "warming" and g["n_days"] == 122 and "122 of 130" in g["note"]
    assert IV.gauge_for(IV.load(tmp_path, "VRT"), None, S)["flag"] == "full"


# ---- Contract Reference
def _yahoo_chain(day="2026-12-18", spot=100.0):
    day = pd.Timestamp(day)
    rows = []
    for exp in ("2027-01-15", "2027-02-19"):
        dte = (pd.Timestamp(exp) - day).days
        for k in range(70, 135, 5):
            for ty in ("C", "P"):
                intrinsic = max(spot - k, 0) if ty == "C" else max(k - spot, 0)
                mid = intrinsic + 6.0 * np.exp(-abs(k - spot) / 12)
                rows.append({"date": day, "expiry": pd.Timestamp(exp), "strike": float(k), "type": ty, "bid": round(mid - 0.2, 2), "ask": round(mid + 0.2, 2), "iv": 0.45,
                             "open_interest": 500.0 if k % 10 == 0 else 50.0, "underlying_close": spot, "dte": dte})
    return pd.DataFrame(rows)


C = CFG["contract_ref"]


def test_expiry_is_the_monthly_14_to_30_days_after_the_anchor_else_45_to_60_dte():
    ch = _yahoo_chain()
    r = CR.build(ch, pd.Timestamp("2026-12-30"), C)                 # anchor 12 days out: Jan 15 is 16 days after it
    assert r["rule"] == "after_anchor" and r["expiry"] == "2027-01-15" and r["days_after_anchor"] == 16
    r2 = CR.build(ch, None, C)                                      # no anchor: 45-60 DTE monthly = Feb 19 (63 DTE is too far, Jan 15 is 28)
    assert r2["rule"] == "none" and r2["available"] is False and "No monthly expiry" in r2["note"]
    ch2 = _yahoo_chain(day="2026-12-28")                            # Feb 19 is 53 days out
    r3 = CR.build(ch2, None, C)
    assert r3["rule"] == "nearest_45_60" and r3["expiry"] == "2027-02-19"
    r4 = CR.build(ch2, pd.Timestamp("2027-03-20"), C)               # anchor 82 days out is not within 30 days
    assert r4["rule"] == "nearest_45_60"


def test_both_sides_two_strikes_break_even_priced_move_and_guardrail_flags():
    r = CR.build(_yahoo_chain(day="2026-12-28"), None, C)
    assert set(r["call"]) == set(r["put"]) == {"near", "further"}
    cn, pn = r["call"]["near"], r["put"]["near"]
    assert abs(cn["delta"] - 0.5) < 0.12 and abs(pn["delta"] - 0.5) < 0.12
    assert r["call"]["further"]["strike"] > cn["strike"] and r["put"]["further"]["strike"] < pn["strike"]
    assert cn["breakeven_pct"] == pytest.approx(((cn["strike"] + cn["ask"]) / 100 - 1) * 100, abs=0.1) and pn["breakeven_pct"] < 0 < cn["breakeven_pct"]
    assert cn["priced_pct"] == pytest.approx(0.45 * np.sqrt(53 / 365) * 100, abs=0.1)
    assert "thin_open_interest" in cn["flags"] or cn["open_interest"] >= 100
    ch = _yahoo_chain(day="2026-12-28"); ch.loc[ch["strike"] == 100.0, ["bid", "ask"]] = [1.0, 2.0]
    wide = CR.build(ch, None, C)["call"]["near"]
    assert wide["strike"] == 100.0 and "wide_gap" in wide["flags"]


def test_no_chain_says_so():
    assert CR.build(None, None, C)["available"] is False and CR.build(pd.DataFrame(), None, C)["available"] is False


def test_iv_is_read_at_the_stock_price_between_the_strikes_around_it():
    """A wide strike grid (high-priced stock) must not blank the day: spot 1341 between strikes 1320 (iv .40) and 1360 (iv .44) reads .40 + .4*(.04) = .416."""
    rows = []
    for dte in (24, 38):
        for ty in ("C", "P"):
            for k, iv in ((1320.0, 0.40), (1360.0, 0.44)):
                rows.append({"expiry": DAY + pd.Timedelta(days=dte), "strike": k, "type": ty, "iv": iv, "dte": dte, "underlying_close": 1341.0, "bid": 40.0, "ask": 42.0})
    r = IV.iv30_one_day(pd.DataFrame(rows), 1341.0, S)
    assert r is not None and r["iv30"] == pytest.approx(0.40 + (1341 - 1320) / 40 * 0.04, abs=0.002)
    lone = pd.DataFrame([x for x in rows if x["strike"] == 1320.0])                  # price above every strike: no reading, never an extrapolation
    assert IV.iv30_one_day(lone, 1341.0, S) is None
    hole = pd.DataFrame([{**x, "strike": 1000.0 if x["strike"] == 1320.0 else 1600.0} for x in rows])   # 60% apart = a hole in the chain
    assert IV.iv30_one_day(hole, 1341.0, S) is None
