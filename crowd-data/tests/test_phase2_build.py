import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data import phase2 as P2

CFG = load_config()
D = pd.bdate_range("2025-01-02", periods=120)


def write_bars(root, name, seed):
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + r.normal(0, 0.01, len(D)))
    o = np.r_[100.0, c[:-1]] * (1 + r.normal(0, 0.004, len(D)))
    df = pd.DataFrame({"date": D, "open": o, "close": c, "split_factor": 1.0})
    p = root / "store" / "stocks"
    p.mkdir(parents=True, exist_ok=True)
    df.to_parquet(p / f"{name}.parquet", index=False)
    return df


@pytest.fixture
def world(tmp_path):
    bars = {n: write_bars(tmp_path, n, i) for i, n in enumerate(["SPY", "QQQ", "SMH", "AAA"])}
    table = pd.DataFrame({"ticker": "AAA", "date": D, "beta_smh": 1.0, "recent_move_x": 1.0})
    return tmp_path, bars, table


def test_row_j_holds_next_sessions_open_weather_and_label(world):
    root, bars, table = world
    t, notes = P2.build(table, root, CFG)
    j = 60
    spy = bars["SPY"]
    assert t["spy_gap"].iloc[j] == pytest.approx(spy["open"].iloc[j + 1] / spy["close"].iloc[j] - 1)       # the gap of session j+1
    assert np.isnan(t["spy_gap"].iloc[-1])                                                                     # the last row has no next session
    assert any("VIX" in g for g in notes["gaps"]) and t["vix_prev"].isna().all()
    a = bars["AAA"]
    o2c = lambda b, i: b["close"].iloc[i] / b["open"].iloc[i] - 1
    adj = pd.Series([o2c(a, i) - 1.0 * o2c(bars["SMH"], i) for i in range(len(D))])
    scale = adj.abs().rolling(60, min_periods=20).mean()
    assert t["y1"].iloc[j] == pytest.approx(adj.iloc[j + 1] / scale.iloc[j])


def test_changing_the_next_close_moves_the_label_but_not_the_features(world):
    root, bars, table = world
    t1, _ = P2.build(table, root, CFG)
    j = 60
    b = bars["AAA"].copy()
    b.loc[j + 1, "close"] *= 1.2                                      # the answer for row j
    b.to_parquet(root / "store" / "stocks" / "AAA.parquet", index=False)
    t2, _ = P2.build(table, root, CFG)
    assert t1["y1"].iloc[j] != t2["y1"].iloc[j]
    for c in ("spy_gap", "qqq_gap", "smh_gap", "breadth_above20", "breadth_gap_up", "days_to_opex", "spy_rv_pct"):
        assert (t1[c].iloc[j] == t2[c].iloc[j]) or (np.isnan(t1[c].iloc[j]) and np.isnan(t2[c].iloc[j])), c


def test_without_events_the_witness_columns_are_empty_and_named_as_a_gap(world):
    root, _, table = world
    t, notes = P2.build(table, root, CFG)
    assert (t["wit_event"] == 0).all() and t["wit_stance"].isna().all()
    assert any("speaker events" in g for g in notes["gaps"])


def test_lists_exclude_new_columns_from_the_phase1_arms_and_hash_is_stable(world):
    root, _, table = world
    tbl = table.assign(**{c: np.random.default_rng(1).normal(size=len(table)) for c in ("good_p", "prevol20", "momentum20", "iv_pct", "iv_missing", "beta_smh", "volume_x", "semis_up", "to_next_earn", "since_last", "filing_burst")})
    t, _ = P2.build(tbl, root, CFG)
    cols = P2.arm_lists(t, CFG)
    assert set(cols["E"]).isdisjoint({"spy_gap", "y1", "wit_event", "days_to_opex"})
    assert set(cols["L"]) >= set(cols["C"]) and "days_to_opex" in cols["L"] and "spy_gap" in cols["SW"] and "wit_power" in cols["SP"]
    assert P2.list_hash(cols) == P2.list_hash(P2.arm_lists(t, CFG))


def test_run_refuses_until_the_lists_are_frozen(world):
    root, _, table = world
    with pytest.raises(Exception):
        P2.run(table, root, CFG)
