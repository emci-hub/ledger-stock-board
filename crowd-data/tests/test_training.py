from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.features import STOCK_FEATURES, stock_features
from crowd_data.labels import build_ticker, label_one
from crowd_data.split import time_split
from crowd_data.strategies import REGISTRY, run_strategies
from crowd_data.train_baseline import evaluate, fire_line, log_trial, to_markdown

CFG = load_config()


def synthetic_stock(n=400, seed=1, start="2019-01-02"):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))
    vol = rng.integers(1_000_000, 3_000_000, n).astype(float)
    vol[::17] *= 3                                       # volume spikes so breakouts can fire
    return pd.DataFrame({"date": dates, "close": close, "adj_close": close, "adj_high": close,
                         "adj_low": close * 0.99, "adj_volume": vol})


# ---- look-ahead: nothing may change when the future is changed ----

@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_strategies_have_no_look_ahead(name):
    s = synthetic_stock()
    cut = s["date"].iloc[250]
    full = REGISTRY[name](s, CFG["strategies"][name])
    future_changed = s.copy()
    later = future_changed["date"] > cut
    future_changed.loc[later, ["adj_close", "adj_high", "adj_volume"]] *= 3
    altered = REGISTRY[name](future_changed, CFG["strategies"][name])
    pd.testing.assert_frame_equal(full[full["date"] <= cut].reset_index(drop=True),
                                  altered[altered["date"] <= cut].reset_index(drop=True))


def test_features_have_no_look_ahead():
    s = synthetic_stock()
    cut = s["date"].iloc[250]
    a = stock_features(s)
    b = s.copy()
    b.loc[b["date"] > cut, ["adj_close", "adj_high", "adj_volume"]] *= 5
    pd.testing.assert_frame_equal(a[a["date"] <= cut].reset_index(drop=True),
                                  stock_features(b)[lambda d: d["date"] <= cut].reset_index(drop=True))


def test_unknown_enabled_strategy_fails():
    cfg = load_config()
    cfg["strategies"]["enabled"] = ["nope"]
    with pytest.raises(KeyError):
        run_strategies(synthetic_stock(), cfg)


# ---- labels ----

L = CFG["labels"]
FEE = L["fee_per_contract"] / L["contract_multiplier"]


def entry(ask=2.0, dte=40):
    return pd.Series({"date": pd.Timestamp("2024-01-02"), "ask": ask, "bid": ask - 0.1, "dte": dte})


def path(bids):
    return pd.DataFrame({"date": pd.bdate_range("2024-01-03", periods=len(bids)), "bid": bids})


def test_target_needs_double_after_costs():
    cost = 2.0 + FEE
    hit = label_one(path([2.5, cost * L["target_multiple"] + FEE + 0.01]), entry(), CFG)
    assert hit["outcome"] == "target"
    miss = label_one(path([cost * L["target_multiple"]]), entry(), CFG)     # bid exactly 2x but fee not covered
    assert miss["outcome"] != "target"


def test_stop_and_timeout_and_no_data():
    cost = 2.0 + FEE
    assert label_one(path([1.9, cost * L["stop_multiple"]]), entry(), CFG)["outcome"] == "stop"
    t = label_one(path([2.1] * 40), entry(dte=10), CFG)                     # time-out at half of 10 days
    assert t["outcome"] == "timeout" and t["exit_date"] <= pd.Timestamp("2024-01-02") + pd.Timedelta(days=5)
    assert label_one(path([]), entry(), CFG)["outcome"] == "no_exit_data"


def test_if_held_multiple_looks_past_the_exit():
    cost = 2.0 + FEE
    r = label_one(path([cost * 2 + FEE + 0.01, cost * 5 + FEE]), entry(), CFG)
    assert r["outcome"] == "target" and r["max_multiple_if_held"] >= 5 - 1e-9


def options_for(stock, ticker="SPY"):
    rows = []
    for _, d in stock.iterrows():
        for exp_days in (10, 38):
            exp = d["date"] + pd.Timedelta(days=exp_days)
            for typ in ("C", "P"):
                k = round(d["close"])
                rows.append({"date": d["date"], "ticker": ticker, "expiry": exp, "strike": float(k), "type": typ,
                             "bid": 2.0, "ask": 2.2, "mid": 2.1, "volume": np.nan, "open_interest": 100.0, "iv": 0.3,
                             "delta": 0.5, "underlying_close": d["close"], "dte": exp_days, "source": "t"})
    # a later quote for every contract so paths exist
    o = pd.DataFrame(rows)
    later = o.copy()
    later["date"] = later["date"] + pd.Timedelta(days=1)
    later["bid"] = 4.6                                      # doubles
    later["dte"] = later["dte"] - 1
    return pd.concat([o, later]).drop_duplicates(["date", "expiry", "strike", "type"], keep="first")


def test_build_ticker_enters_next_day_and_labels_buckets():
    s = synthetic_stock(n=250)
    df = build_ticker("SPY", s, options_for(s), CFG)
    assert len(df) and (df["entry_date"] > df["signal_date"]).all()   # entry strictly after the signal day
    assert set(df["bucket"]) <= set(L["buckets"])
    assert set(STOCK_FEATURES) <= set(df.columns)
    assert df["oi_atm"].notna().any()                                  # SPY may use open interest
    df2 = build_ticker("NVDA", s, options_for(s, "NVDA"), CFG)
    assert df2["oi_atm"].isna().all()                                  # others may not


# ---- split, models, trial log ----

def labelled(n=200, start="2019-03-01"):
    rng = np.random.default_rng(3)
    d = pd.bdate_range(start, periods=n, freq="5B")
    ret = rng.normal(5, 60, n)
    df = pd.DataFrame({"ticker": np.where(np.arange(n) % 3 == 0, "B", "A"), "strategy": "s", "bucket": "dte_30_45",
                       "direction": "C", "signal_date": d, "exit_date": d + pd.Timedelta(days=10),
                       "return_pct": ret, "outcome": "timeout", "max_multiple_if_held": rng.uniform(0, 6, n)})
    for f in STOCK_FEATURES + ["iv_atm", "oi_atm"]:
        df[f] = rng.normal(size=n)
    for m in L["fire_multiples"]:
        df[f"reached_{m}x"] = df["max_multiple_if_held"] >= m
    return df


def test_time_split_never_overlaps_or_touches_holdout():
    df = labelled(n=400)
    tr, te = time_split(df, CFG)
    assert tr["exit_date"].max() < pd.Timestamp(CFG["split"]["test_start"]) <= te["signal_date"].min()
    assert te["exit_date"].max() < pd.Timestamp(CFG["training"]["holdout_start"])


def test_evaluate_uses_tiers(tmp_path):
    df = labelled(n=400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    res = evaluate(df, tiers, CFG)
    assert {"train_FULL", "test_FULL", "test_PARTIAL"} <= set(res["set"])
    assert {"logistic", "gradient_boosting", "all_rule_signals"} <= set(res["model"])
    new_only = evaluate(df, pd.DataFrame({"ticker": ["A", "B"], "tier": ["NEW", "NEW"]}), CFG)
    assert new_only.empty                                              # NEW never trained or tested
    fire = fire_line(df, CFG)
    assert "cases" in fire.columns
    key = log_trial(res, CFG, len(df), tmp_path / "trial_log.csv")
    log_trial(res, CFG, len(df), tmp_path / "trial_log.csv")
    log = pd.read_csv(tmp_path / "trial_log.csv")
    assert len(log) == 2 and (log["settings_id"] == key).all()
    assert "not a claim" in to_markdown(res, fire, key, CFG)
