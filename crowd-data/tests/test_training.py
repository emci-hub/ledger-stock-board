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

from fixtures import all_strategies_cfg  # noqa: E402

CFG = all_strategies_cfg()


def synthetic_stock(n=400, seed=1, start="2019-01-02"):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))
    vol = rng.integers(1_000_000, 3_000_000, n).astype(float)
    vol[::17] *= 3                                       # volume spikes so breakouts can fire
    return pd.DataFrame({"date": dates, "close": close, "adj_close": close, "adj_high": close,
                         "adj_low": close * 0.99, "adj_volume": vol})


# ---- look-ahead: nothing may change when the future is changed ----

def synthetic_ctx(s, seed=2):
    """Daily option chain (one ~30-day expiry, 5 strikes, C and P, IV and volume) plus quarterly earnings."""
    rng = np.random.default_rng(seed)
    rows = []
    for d, c in zip(s["date"], s["close"]):
        exp = d + pd.Timedelta(days=30)
        for k in np.round(c * np.array([0.9, 0.95, 1.0, 1.05, 1.1]), 2):
            for t in ("C", "P"):
                rows.append({"date": d, "expiry": exp, "strike": k, "type": t, "underlying_close": c,
                             "iv": 0.3 + rng.normal(0, 0.03), "volume": float(rng.integers(100, 5000)),
                             "bid": 1.0, "ask": 1.1})
    opts = pd.DataFrame(rows)
    days = s["date"].iloc[30::63].reset_index(drop=True)
    earn = pd.DataFrame({"report_date": days, "when": np.where(np.arange(len(days)) % 2, "After market close",
                                                               "Before market open"),
                         "surprise_pct": rng.choice([-10.0, 10.0], len(days))})
    return {"options": opts, "earnings": earn}


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_strategies_have_no_look_ahead(name):
    s = synthetic_stock()
    ctx = synthetic_ctx(s)
    cut = s["date"].iloc[250]
    full = REGISTRY[name](s, CFG["strategies"][name], ctx)
    fs = s.copy()
    fs.loc[fs["date"] > cut, ["close", "adj_close", "adj_high", "adj_low", "adj_volume"]] *= 3
    fo = ctx["options"].copy()
    fo.loc[fo["date"] > cut, ["iv", "volume", "underlying_close"]] *= 3
    fe = ctx["earnings"].copy()
    later = fe["report_date"] > cut
    fe.loc[later, "surprise_pct"] *= -1                        # only the outcome changes; dates are scheduled
    fe.loc[later, "when"] = "After market close"
    altered = REGISTRY[name](fs, CFG["strategies"][name], {"options": fo, "earnings": fe})
    pd.testing.assert_frame_equal(full[full["date"] <= cut].reset_index(drop=True),
                                  altered[altered["date"] <= cut].reset_index(drop=True))


def test_every_enabled_strategy_is_claude_proposed_and_registered():
    assert CFG["strategies"]["enabled"] and all(n in REGISTRY for n in CFG["strategies"]["enabled"])
    assert all(n.startswith("cp_") for n in CFG["strategies"]["enabled"])   # clearly labelled until emci swaps


def _flat(n=300, start="2020-01-02"):
    d = pd.bdate_range(start, periods=n)
    c = np.linspace(100, 130, n)                                 # steady uptrend, 1% daily range
    return pd.DataFrame({"date": d, "close": c, "adj_close": c, "adj_high": c * 1.005, "adj_low": c * 0.995,
                         "adj_volume": np.full(n, 1e6)})


def test_a_volume_breakout_both_ways():
    s = _flat()
    s.loc[260, ["adj_close", "adj_high"]] = [150, 150]
    s.loc[260, "adj_volume"] = 5e6
    s.loc[280, ["adj_close", "adj_low"]] = [100, 100]
    s.loc[280, "adj_volume"] = 5e6
    out = REGISTRY["cp_volume_breakout"](s, CFG["strategies"]["cp_volume_breakout"], {})
    got = dict(zip(out["date"], out["direction"]))
    assert got.get(s["date"][260]) == "C" and got.get(s["date"][280]) == "P"


def test_b_near_52w_high_fires_on_return_not_every_day():
    s = _flat()
    s.loc[260:269, "adj_close"] = s.loc[260:269, "adj_close"] * 0.9     # pull back 10 days
    out = REGISTRY["cp_near_52w_high"](s, CFG["strategies"]["cp_near_52w_high"], {})
    assert list(out["date"]) == [s["date"][270]] and set(out["direction"]) == {"C"}


def test_c_capitulation_in_uptrend():
    s = _flat()
    s.loc[250:252, "adj_close"] = s.loc[249, "adj_close"] * np.array([0.98, 0.96, 0.93])
    s.loc[252, "adj_volume"] = 3e6
    out = REGISTRY["cp_capitulation"](s, CFG["strategies"]["cp_capitulation"], {})
    assert s["date"][252] in set(out["date"]) and set(out["direction"]) == {"C"}


def test_d_post_earnings_drift_follows_move_that_agrees_with_surprise():
    s = _flat()
    s.loc[200:, "adj_close"] *= 1.08                              # +8% gap on day 200 (report after close day 199)
    s.loc[250:, "adj_close"] *= 1.08                              # +8% on day 250, but surprise negative: skip
    earn = pd.DataFrame({"report_date": [s["date"][199], s["date"][250]],
                         "when": ["After market close", "Before market open"], "surprise_pct": [12.0, -5.0]})
    out = REGISTRY["cp_post_earnings_drift"](s, CFG["strategies"]["cp_post_earnings_drift"], {"earnings": earn})
    assert list(out["date"]) == [s["date"][200]] and list(out["direction"]) == ["C"]


def test_e_pre_earnings_runup_signals_days_before():
    s = _flat()
    p = CFG["strategies"]["cp_pre_earnings_runup"]
    earn = pd.DataFrame({"report_date": [s["date"][250]], "when": ["Before market open"], "surprise_pct": [1.0]})
    out = REGISTRY["cp_pre_earnings_runup"](s, p, {"earnings": earn})
    assert list(out["date"]) == [s["date"][250 - p["days_before"]]] and list(out["direction"]) == ["C"]


def _chain(s, iv_call, iv_put, pvol, cvol):
    rows = []
    for i, (d, c) in enumerate(zip(s["date"], s["close"])):
        for t, iv, v in (("C", iv_call[i], cvol[i]), ("P", iv_put[i], pvol[i])):
            rows.append({"date": d, "expiry": d + pd.Timedelta(days=30), "strike": round(c), "type": t,
                         "underlying_close": c, "iv": iv, "volume": v})
    return pd.DataFrame(rows)


def test_f_iv_spread_both_ways_and_g_put_call_fear():
    s = _flat(n=120)
    rng = np.random.default_rng(3)
    call = 0.30 + rng.normal(0, 0.002, 120)
    put = np.full(120, 0.30)
    call[100], call[110] = 0.36, 0.24
    pvol = 1000 + rng.normal(0, 20, 120)
    pvol[105] = 4000
    ctx = {"options": _chain(s, call, put, pvol, np.full(120, 1000.0))}
    f = REGISTRY["cp_iv_spread"](s, CFG["strategies"]["cp_iv_spread"], ctx)
    got = dict(zip(f["date"], f["direction"]))
    assert got.get(s["date"][100]) == "C" and got.get(s["date"][110]) == "P"
    g = REGISTRY["cp_put_call_extreme"](s, CFG["strategies"]["cp_put_call_extreme"], ctx)
    assert dict(zip(g["date"], g["direction"])).get(s["date"][105]) == "C"      # fear extreme: contrarian call


def test_options_strategies_stay_quiet_without_data():
    s = _flat()
    no_vol = _chain(s, np.full(300, 0.3), np.full(300, 0.3), np.full(300, np.nan), np.full(300, np.nan))
    assert REGISTRY["cp_put_call_extreme"](s, CFG["strategies"]["cp_put_call_extreme"], {"options": no_vol}).empty
    for n in ("cp_iv_spread", "cp_put_call_extreme", "cp_post_earnings_drift", "cp_pre_earnings_runup"):
        assert REGISTRY[n](s, CFG["strategies"][n], {}).empty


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


def test_recency_weighting_is_off_by_default_and_reports_both_when_on():
    import copy

    from crowd_data.train_baseline import recency_weights
    rw = CFG["model"]["recency_weighting"]
    assert rw["enabled"] is False                                          # dial ships off
    df = labelled(n=400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    assert not any(m.endswith("+recency") for m in evaluate(df, tiers, CFG)["model"])
    on = copy.deepcopy(CFG)
    on["model"]["recency_weighting"]["enabled"] = True
    models_seen = set(evaluate(df, tiers, on)["model"])
    assert {"logistic", "logistic+recency", "gradient_boosting", "gradient_boosting+recency"} <= models_seen
    hl = rw["half_life_years"]
    d = pd.Series(pd.to_datetime(["2020-01-01", "2022-01-01"]))
    w = recency_weights(pd.Series([d[1] - pd.Timedelta(days=round(hl * 365.25)), d[1]]), hl)
    assert w[0] == pytest.approx(0.5, abs=0.01) and w[1] == 1.0            # half_life back counts half
