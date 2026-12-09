from datetime import date, timedelta

import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.tiers import FULL, NEW, NO_DATA, PARTIAL, TickerStats, apply_tiers, compute_tier

CFG = load_config()
T = CFG["tiers"]
AS_OF = date(2026, 12, 9)


def years_ago(y: float) -> date:
    return AS_OF - timedelta(days=round(y * 365.25))


def opt_days(y: float) -> int:
    return round(y * 252)


def stats(stock_years, option_years=0.0, missing=0.0):
    return TickerStats("X", years_ago(stock_years), AS_OF, opt_days(option_years), missing)


def test_new_under_cutoff():
    tier, _ = compute_tier(stats(T["new_max_years"] / 2), AS_OF, CFG)
    assert tier == NEW


def test_full_needs_stock_and_options():
    long = T["full_min_stock_years"] + 1
    assert compute_tier(stats(long, T["full_min_option_years"] + 0.1), AS_OF, CFG)[0] == FULL
    assert compute_tier(stats(long, 0), AS_OF, CFG)[0] == PARTIAL


def test_partial_between_cutoffs():
    mid = (T["new_max_years"] + T["full_min_stock_years"]) / 2
    assert compute_tier(stats(mid, mid), AS_OF, CFG)[0] == PARTIAL


def test_missing_days_cap_at_partial():
    long = T["full_min_stock_years"] + 1
    tier, reason = compute_tier(stats(long, long, T["max_missing_day_pct"] + 1), AS_OF, CFG)
    assert tier == PARTIAL and "missing" in reason


def test_no_data():
    assert compute_tier(TickerStats("X", None, None), AS_OF, CFG)[0] == NO_DATA


def test_flags_and_labels():
    table, _ = apply_tiers(None, [TickerStats("NEWCO", years_ago(0.2), AS_OF)], AS_OF, CFG)
    row = table.iloc[0]
    assert row["tier"] == NEW and not row["train_ok"] and row["label"] == T["new_label"]


def test_promotion_is_logged_with_reason():
    first_seen = years_ago(T["new_max_years"] - 0.05)
    s = TickerStats("ANT", first_seen, AS_OF)
    table1, log1 = apply_tiers(None, [s], AS_OF, CFG)
    assert table1.iloc[0]["tier"] == NEW and len(log1) == 1

    later = AS_OF + timedelta(days=60)
    s2 = TickerStats("ANT", first_seen, later)
    table2, log2 = apply_tiers(table1, [s2], later, CFG)
    assert table2.iloc[0]["tier"] == PARTIAL
    change = log2.iloc[0]
    assert (change["old_tier"], change["new_tier"]) == (NEW, PARTIAL)
    assert change["reason"] and change["date"] == pd.Timestamp(later)

    table3, log3 = apply_tiers(table2, [s2], later, CFG)
    assert log3.empty                       # no change, nothing logged
