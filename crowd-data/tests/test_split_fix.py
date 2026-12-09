"""Split adjustment fixes from the 2026-12-09 cross-check (55 of 381 flagged).

Prices are real raw closes (rounded); yfinance's adjusted close for the first date is the target.
AMZN/GOOGL: DoltHub listed the 20:1 split twice (announcement and ex-date), so ours came out 20x too low.
POET: reverse split (1-for-10) missing from the table, so ours stayed 10x too low.
TSLA: ours was 1.25x too high (15 vs 12): the 2020 "5-for-1" came through as 4.
"""
import pandas as pd
import pytest

from crowd_data.adjust import adjust, clean_splits, factors_from_adjusted
from crowd_data.config import load_config
from crowd_data.sources import dolthub_stocks

CFG = load_config()
TOL = CFG["adjust"]["split_gap_tolerance_pct"]
STEP = CFG["adjust"]["factor_step_pct"]
GAP = CFG["crosscheck"]["max_gap_pct"]


def ohlcv(ticker, closes):
    return pd.DataFrame([{"date": d, "act_symbol": ticker, "open": c, "high": c, "low": c, "close": c, "volume": 1000}
                         for d, c in closes])


def table(ticker, rows):
    return pd.DataFrame([{"act_symbol": ticker, "ex_date": d, "to_factor": to, "for_factor": fr} for d, to, fr in rows],
                        columns=["act_symbol", "ex_date", "to_factor", "for_factor"])


NO_DIVS = pd.DataFrame(columns=["act_symbol", "ex_date", "amount"])

AMZN = [("2017-03-07", 846.0), ("2022-03-09", 2785.58), ("2022-03-10", 2936.35),
        ("2022-06-03", 2447.0), ("2022-06-06", 124.79), ("2024-01-02", 149.93)]
GOOGL = [("2017-03-07", 842.47), ("2022-02-01", 2757.57), ("2022-02-02", 2960.0),
         ("2022-07-15", 2235.55), ("2022-07-18", 109.03), ("2024-01-02", 138.17)]


def close_on(df, day):
    return df.set_index("date").loc[day, "adj_close"]


def off_pct(ours, ref):
    return abs(ours / ref - 1) * 100


@pytest.mark.parametrize("ticker,prices,announced,ex,yf_2017", [
    ("AMZN", AMZN, "2022-03-10", "2022-06-06", 42.301),
    ("GOOGL", GOOGL, "2022-02-02", "2022-07-18", 42.124),
])
def test_split_listed_twice_is_applied_once(ticker, prices, announced, ex, yf_2017):
    splits = table(ticker, [(announced, 20, 1), (ex, 20, 1)])          # the duplicate that made us 20x too low
    df, notes = adjust(ohlcv(ticker, prices), splits, NO_DIVS, tolerance_pct=TOL)
    assert off_pct(close_on(df, "2017-03-07"), yf_2017) < GAP
    assert any("not seen in prices" in n and announced in n for n in notes)


def test_same_split_on_the_same_trading_day_counts_once():
    splits = table("AMZN", [("2022-06-04", 20, 1), ("2022-06-06", 20, 1)])     # Saturday + Monday = one day
    df, notes = adjust(ohlcv("AMZN", AMZN), splits, NO_DIVS, tolerance_pct=TOL)
    assert off_pct(close_on(df, "2017-03-07"), 42.301) < GAP
    assert any("listed twice" in n for n in notes)


def test_without_checking_the_old_double_count_is_reproduced():
    splits = table("AMZN", [("2022-03-10", 20, 1), ("2022-06-06", 20, 1)])
    df, _ = adjust(ohlcv("AMZN", AMZN), splits, NO_DIVS)                       # tolerance None = old behaviour
    assert close_on(df, "2017-03-07") == pytest.approx(846.0 / 400)            # the 2.115 in emci's log


POET = [("2017-03-07", 0.27), ("2022-11-30", 0.30), ("2022-12-01", 2.95), ("2024-01-02", 1.10)]


def test_reverse_split_from_the_table_scales_old_prices_up():
    splits = table("POET", [("2022-12-01", 1, 10)])                             # 1-for-10
    df, notes = adjust(ohlcv("POET", POET), splits, NO_DIVS, tolerance_pct=TOL)
    assert off_pct(close_on(df, "2017-03-07"), 2.70) < GAP and notes == []


def td_frames(prices, divisors):
    """Raw closes -> (raw, split-adjusted, all-adjusted) frames the way Twelve Data returns them (5 decimals)."""
    raw = pd.DataFrame([{"date": d, "close": c} for d, c in prices])
    adj = pd.DataFrame([{"date": d, "close": round(c / k, 5)} for (d, c), k in zip(prices, divisors)])
    return raw, adj, adj.copy()


def test_reverse_split_missing_from_the_table_comes_from_twelve_data():
    raw, by_splits, by_all = td_frames(POET, [0.1, 0.1, 1, 1])
    factors, notes = factors_from_adjusted(raw, by_splits, by_all, STEP)
    df, _ = adjust(ohlcv("POET", POET), None, None, factors=factors)
    assert off_pct(close_on(df, "2017-03-07"), 2.70) < GAP
    assert notes == ["split x0.1 on 2022-12-01 (from Twelve Data)"]


TSLA = [("2017-03-07", 247.37), ("2020-08-28", 2213.40), ("2020-08-31", 498.32),
        ("2022-08-24", 891.29), ("2022-08-25", 296.07), ("2024-01-02", 248.42)]


def test_tsla_both_splits_from_twelve_data():
    raw, by_splits, by_all = td_frames(TSLA, [15, 15, 3, 3, 1, 1])
    factors, notes = factors_from_adjusted(raw, by_splits, by_all, STEP)
    df, _ = adjust(ohlcv("TSLA", TSLA), None, None, factors=factors)
    assert off_pct(close_on(df, "2017-03-07"), 16.491) < GAP                   # was 1.25x too high
    assert df.set_index("date").loc["2017-03-07", "adj_volume"] == pytest.approx(1000 * 15)
    assert len(notes) == 2 and "2020-08-31" in notes[0] and "2022-08-25" in notes[1]


def test_amzn_from_twelve_data_needs_no_table():
    raw, by_splits, by_all = td_frames(AMZN, [20, 20, 20, 20, 1, 1])
    factors, _ = factors_from_adjusted(raw, by_splits, by_all, STEP)
    df, _ = adjust(ohlcv("AMZN", AMZN), None, None, factors=factors)
    assert off_pct(close_on(df, "2017-03-07"), 42.301) < GAP


def test_dividends_come_from_the_all_adjusted_series():
    raw, by_splits, _ = td_frames(TSLA, [15, 15, 3, 3, 1, 1])
    by_all = by_splits.assign(close=by_splits["close"] * [0.98, 0.98, 0.99, 0.99, 1, 1])
    factors, _ = factors_from_adjusted(raw, by_splits, by_all, STEP)
    assert factors["div_factor"].iloc[0] == pytest.approx(0.98, rel=1e-4)
    assert factors["split_factor"].iloc[0] == pytest.approx(1 / 15, rel=1e-4)  # dividends never look like splits


def test_history_start_override_drops_another_listings_rows(tmp_path):
    first = CFG["adjust"]["history_start_overrides"]["DELL"]
    rows = ohlcv("DELL", [("2017-03-07", 57.2), (first, 34.0), ("2024-01-02", 76.0)])
    res = dolthub_stocks.write_ticker("DELL", rows, table("DELL", []), NO_DIVS, tmp_path, "test",
                                      lambda *_: None, cfg=CFG)
    assert res["ok"] and res["first"] == first


def test_clean_splits_keeps_events_outside_the_price_history():
    dates = pd.DatetimeIndex(pd.to_datetime(["2020-01-02", "2020-01-03"]))
    s = pd.DataFrame({"ex_date": pd.to_datetime(["2015-01-02"]), "factor": [0.5]})
    kept, notes = clean_splits(dates, pd.Series([10.0, 10.0], index=dates), s, TOL)
    assert len(kept) == 1 and notes == []


def store_frame(prices, div=None):
    df = pd.DataFrame({"date": pd.to_datetime([d for d, _ in prices]), "close": [c for _, c in prices]})
    for c in ("open", "high", "low"):
        df[c] = df["close"]
    df["split_factor"] = 1.0
    df["div_factor"] = div if div is not None else 1.0
    return df


WDC = [("2025-02-19", 69.0), ("2025-02-20", 70.0), ("2025-02-21", 70.0), ("2025-02-24", 52.0), ("2025-02-25", 53.0)]
SNDK = [("2025-02-24", 54.0), ("2025-02-25", 55.0)]


def write_store(tmp_path, frames):
    for t, df in frames.items():
        df.to_parquet(tmp_path / f"{t}.parquet", index=False)


def test_spinoff_scales_the_parent_before_the_ex_date_and_is_idempotent(tmp_path):
    from crowd_data.adjust import apply_spinoffs
    spins, days = CFG["adjust"]["spinoffs"], CFG["adjust"]["spinoff_search_days"]
    assert spins["WDC"][0]["child"] == "SNDK"
    write_store(tmp_path, {"WDC": store_frame(WDC), "SNDK": store_frame(SNDK)})
    f = 1 - spins["WDC"][0]["ratio"] * 54.0 / 70.0
    for _ in range(2):                                                         # second run changes nothing
        apply_spinoffs(tmp_path, {"WDC": spins["WDC"]}, days, log=lambda *_: None)
        by = pd.read_parquet(tmp_path / "WDC.parquet").set_index("date")
        assert by.loc["2025-02-21", "adj_close"] == pytest.approx(70.0 * f)
        assert by.loc["2025-02-24", "adj_close"] == 52.0
        assert by.loc["2025-02-21", "close"] == 70.0                           # raw untouched for options


def test_spinoff_ex_date_is_matched_from_prices(tmp_path):
    from crowd_data.adjust import spinoff_factors
    ev = {"child": "SNDK", "ratio": 1 / 3, "ex_date": "2025-02-21"}            # a day early on purpose
    s, note = spinoff_factors(store_frame(WDC), store_frame(SNDK), ev, CFG["adjust"]["spinoff_search_days"])
    assert "2025-02-24" in note and s["2025-02-21"] < 1 and s["2025-02-24"] == 1


def test_spinoff_without_child_prices_is_left_alone_and_said_so(tmp_path):
    from crowd_data.adjust import apply_spinoffs
    write_store(tmp_path, {"WDC": store_frame(WDC)})
    notes = apply_spinoffs(tmp_path, {"WDC": CFG["adjust"]["spinoffs"]["WDC"]}, CFG["adjust"]["spinoff_search_days"],
                           log=lambda *_: None)
    assert "not adjusted" in notes["WDC"][0]
    assert (pd.read_parquet(tmp_path / "WDC.parquet")["spinoff_factor"] == 1).all()


def test_spinoff_already_in_the_vendor_adjustment_is_not_applied_twice():
    from crowd_data.adjust import spinoff_factors
    vendor = [0.743, 0.743, 0.743, 1.0, 1.0]                                  # Twelve Data already took it out
    s, note = spinoff_factors(store_frame(WDC, div=vendor), store_frame(SNDK),
                              {"child": "SNDK", "ratio": 1 / 3, "ex_date": "2025-02-24"},
                              CFG["adjust"]["spinoff_search_days"])
    assert s is None and "already" in note


def test_twelve_data_spinoff_step_adjusts_price_not_volume():
    """Real run 2026-12-09: Twelve Data's split series had WDC x1.323 on 2025-02-24 (SanDisk spin-off)."""
    raw, by_splits, by_all = td_frames(WDC, [1.323, 1.323, 1.323, 1, 1])
    factors, notes = factors_from_adjusted(raw, by_splits, by_all, STEP, CFG["adjust"]["split_ratio_max_denominator"],
                                           CFG["adjust"]["split_ratio_tolerance_pct"])
    assert (factors["split_factor"] == 1.0).all()                             # volume untouched
    assert factors["div_factor"].iloc[0] == pytest.approx(1 / 1.323, rel=1e-4)
    assert "spin-off" in notes[0] and "2025-02-24" in notes[0]


@pytest.mark.parametrize("r,is_split", [(20, True), (0.1, True), (1.5, True), (8, True),
                                        (1.323, False), (1.973, False), (1.335, False), (1.086, False), (1.806, False)])
def test_split_ratio_check_on_the_real_events(r, is_split):
    from crowd_data.adjust import is_split_ratio
    a = CFG["adjust"]
    assert is_split_ratio(r, a["split_ratio_max_denominator"], a["split_ratio_tolerance_pct"]) is is_split


def test_config_spinoff_is_not_applied_again_when_twelve_data_has_it(tmp_path):
    from crowd_data.adjust import apply_spinoffs
    parent = store_frame(WDC, div=[1 / 1.323] * 3 + [1.0, 1.0])
    write_store(tmp_path, {"WDC": parent, "SNDK": store_frame(SNDK)})
    notes = apply_spinoffs(tmp_path, {"WDC": CFG["adjust"]["spinoffs"]["WDC"]}, CFG["adjust"]["spinoff_search_days"],
                           log=lambda *_: None)
    assert "already" in notes["WDC"][0]
    assert (pd.read_parquet(tmp_path / "WDC.parquet")["spinoff_factor"] == 1).all()


def klac_like(bug: bool):
    """10:1 split on 2026-06-12. Raw price ~600 before, ~70 after; quarterly dividend $1.50 raw before, $0.17 after.
    Twelve Data's bug: the pre-split dividends taken out at $1.50 against the split-adjusted ~$60 price."""
    days = pd.bdate_range("2025-01-02", "2026-12-08")
    split_day = pd.Timestamp("2026-06-12")
    raw = pd.Series([600.0 if d < split_day else 70.0 for d in days], index=days)
    sf = pd.Series([0.1 if d < split_day else 1.0 for d in days], index=days)
    ex = [d for d in days if d.month in (2, 5, 8, 11) and d.day == 14]
    f_true = {d: (1.5 / 600 if d < split_day else 0.17 / 70) for d in ex}
    div = pd.Series(1.0, index=days)
    for d, f in f_true.items():
        div[days < d] *= 1 - (f * 10 if bug and d < split_day else f)
    frame = lambda s: pd.DataFrame({"date": days, "close": s.values})
    return frame(raw), frame(raw * sf), frame(raw * sf * div), f_true, days


def run_factors(raw, by_splits, by_all):
    a = CFG["adjust"]
    return factors_from_adjusted(raw, by_splits, by_all, STEP, a["split_ratio_max_denominator"],
                                 a["split_ratio_tolerance_pct"], a["dividend_check"])


def test_dividends_not_rescaled_for_a_later_split_are_fixed():
    raw, by_splits, by_all, f_true, days = klac_like(bug=True)
    factors, notes = run_factors(raw, by_splits, by_all)
    want = 1.0
    for d, f in f_true.items():
        want *= 1 - f                                                         # every dividend counted once, true size
    assert factors["div_factor"].iloc[0] == pytest.approx(want, rel=1e-3)
    assert any("too big" in n for n in notes)


def test_correct_vendor_dividends_are_left_alone():
    raw, by_splits, by_all, _, _ = klac_like(bug=False)
    factors, notes = run_factors(raw, by_splits, by_all)
    vendor = (by_all["close"] / by_splits["close"]).values
    assert factors["div_factor"].values == pytest.approx(vendor, rel=1e-9)
    assert not any("too big" in n for n in notes)


def test_real_dividend_cut_across_a_small_spinoff_is_not_scaled():
    """WDC: $0.50 dividends until 2020, none, then $0.10 from 2025, with the x1.323 SanDisk spin-off between.
    The 2026-12-09 v3 run wrongly took the cut for a vendor slip (WDC 2017 went 2.8% high vs yfinance)."""
    days = pd.bdate_range("2019-01-02", "2025-12-31")
    spin = pd.Timestamp("2025-02-24")
    raw = pd.Series([70.0 if d < spin else 52.0 for d in days], index=days)
    sf = pd.Series([1 / 1.323 if d < spin else 1.0 for d in days], index=days)
    ex = [d for d in days if d.day == 14 and d.month in (1, 4, 7, 10) and (d.year <= 2019 or d >= spin)]
    div = pd.Series(1.0, index=days)
    for d in ex:
        div[days < d] *= 1 - ((0.5 / 70) / 1.323 if d < spin else 0.10 / 52)
    frame = lambda s: pd.DataFrame({"date": days, "close": s.values})
    factors, notes = run_factors(frame(raw), frame(raw * sf), frame(raw * sf * div))
    assert not any("too big" in n for n in notes)
