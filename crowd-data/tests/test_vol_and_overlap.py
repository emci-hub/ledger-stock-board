"""Dials features.vol_set and data_check.strict.overlap (options-trader review, 2026-12-10). Both ship off."""
import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import data_check
from crowd_data.config import load_config
from crowd_data.core import risk_tiers
from crowd_data.features import (OPTION_FEATURES, STOCK_FEATURES, VOL_FEATURES, earnings_in_life, feature_list,
                                 iv_percentile, vol_features)
from crowd_data.labels import build_ticker
from crowd_data.train_baseline import block_t, evaluate, metrics

from fixtures import all_strategies_cfg  # noqa: E402
from test_model_suite import TIERS, synth_labels
from test_training import labelled, options_for, synthetic_stock

CFG = all_strategies_cfg()


def vol_on(cfg=CFG):
    c = copy.deepcopy(cfg)
    c["features"]["vol_set"]["enabled"] = True
    return c


def overlap_on(cfg=CFG):
    c = copy.deepcopy(cfg)
    c["data_check"]["strict"]["overlap"]["enabled"] = True
    return c


def test_both_dials_ship_off():
    cfg = load_config()
    assert cfg["features"]["vol_set"]["enabled"] is False
    assert cfg["data_check"]["strict"]["overlap"]["enabled"] is False
    assert feature_list(cfg) == STOCK_FEATURES + OPTION_FEATURES


# ---- volatility features ----

def chain(und=100.0):
    """Puts and calls at two expiries; put skew: the further below the money, the higher the IV."""
    rows = []
    v = CFG["features"]["vol_set"]
    for dte, base in ((v["near_dte"], 0.40), (v["far_dte"], 0.30)):
        for k in (und * (1 - v["skew_otm_pct"] / 100), und, und * 1.1):
            for typ in ("C", "P"):
                skew = 0.08 if (typ == "P" and k < und) else 0.0
                rows.append({"type": typ, "strike": k, "dte": dte, "iv": base + skew})
    return pd.DataFrame(rows)


def test_vol_features_read_the_signal_day_chain():
    day = pd.Timestamp("2024-03-01")
    series = pd.Series(np.linspace(0.2, 0.4, 100), index=pd.bdate_range(end=day, periods=100))
    f = vol_features(chain(), 100.0, day, series, 0.25, None, vol_on())
    assert f["iv_rv_gap"] == pytest.approx(0.40 - 0.25)                # today's ATM IV minus realized vol
    assert f["term_slope"] == pytest.approx(0.30 - 0.40)                # far minus near: inverted (fear)
    assert f["skew"] == pytest.approx(0.08)                             # OTM put IV over ATM put IV
    assert f["iv_pct"] == pytest.approx(100.0)                          # highest IV of the window
    assert np.isnan(f["days_to_earnings"])                              # no earnings data: unknown, not 0


def test_missing_inputs_stay_unknown():
    f = vol_features(None, None, pd.Timestamp("2024-03-01"), pd.Series(dtype=float), np.nan, None, vol_on())
    assert all(np.isnan(v) for v in f.values())
    one_expiry = chain()[lambda c: c["dte"] == CFG["features"]["vol_set"]["far_dte"]]
    assert np.isnan(vol_features(one_expiry, 100.0, pd.Timestamp("2024-03-01"), pd.Series(dtype=float), 0.2,
                                 None, vol_on())["term_slope"])          # one expiry: no slope, not 0


def test_iv_percentile_has_no_look_ahead_and_needs_history():
    v = CFG["features"]["vol_set"]
    idx = pd.bdate_range("2023-01-02", periods=300)
    s = pd.Series(np.random.default_rng(1).uniform(0.2, 0.5, 300), index=idx)
    day = idx[200]
    changed = s.copy()
    changed[idx > day] = 9.0
    assert iv_percentile(s, day, v["rank_days"], v["rank_min_days"]) == \
        iv_percentile(changed, day, v["rank_days"], v["rank_min_days"])
    assert np.isnan(iv_percentile(s, idx[v["rank_min_days"] - 2], v["rank_days"], v["rank_min_days"]))


def test_earnings_in_life_and_days_to_earnings():
    e = pd.DataFrame({"report_date": pd.to_datetime(["2024-01-10", "2024-04-10"])})
    day = pd.Timestamp("2024-03-01")
    assert earnings_in_life(e, day, pd.Timestamp("2024-04-19")) == 1.0
    assert earnings_in_life(e, day, pd.Timestamp("2024-03-28")) == 0.0
    assert np.isnan(earnings_in_life(None, day, pd.Timestamp("2024-04-19")))
    assert np.isnan(earnings_in_life(e, pd.Timestamp("2024-05-01"), pd.Timestamp("2024-06-01")))  # none known
    f = vol_features(chain(), 100.0, day, pd.Series(dtype=float), 0.2, e, vol_on())
    assert f["days_to_earnings"] == 40.0


def test_labels_carry_vol_features_only_with_the_dial_on():
    s = synthetic_stock(n=250)
    off = build_ticker("SPY", s, options_for(s), CFG)
    assert not set(VOL_FEATURES) & set(off.columns)
    on = build_ticker("SPY", s, options_for(s), vol_on())
    assert set(VOL_FEATURES) <= set(on.columns) and len(on) == len(off)
    assert on["iv_rv_gap"].notna().any()


def test_models_run_with_the_dial_on_even_on_old_labels():
    res = evaluate(labelled(n=400), pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]}), vol_on())
    assert {"logistic", "gradient_boosting"} <= set(res["model"])       # missing vol columns = all unknown


# ---- overlap-honest luck bar ----

def test_same_window_trades_count_as_one_bet():
    bd = CFG["data_check"]["strict"]["overlap"]["block_days"]
    rng = np.random.default_rng(5)
    spread_out = pd.Series(pd.bdate_range("2024-01-02", periods=40, freq=f"{bd * 2}D"))
    r = pd.Series(rng.normal(10, 40, 40))
    t_free, g_free = block_t(r, spread_out, bd)
    assert g_free == 40                                                 # far apart: every trade its own bet
    copies = pd.concat([r] * 5, ignore_index=True)                      # same trade copied 5 times, same days
    dates = pd.concat([spread_out] * 5, ignore_index=True)
    t_dup, g_dup = block_t(copies, dates, bd)
    plain = copies.mean() / (copies.std(ddof=1) / np.sqrt(len(copies)))
    assert g_dup == 40 and abs(t_dup) < abs(plain) * 0.6                         # plain t is flattered ~sqrt(5)
    assert t_dup == pytest.approx(t_free, rel=0.05)
    assert "t_block" not in metrics(r) and metrics(r, dates.iloc[:40], bd)["n_blocks"] == 40


def test_data_check_uses_the_overlap_t_only_when_on():
    labels = labelled(400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    cfg = copy.deepcopy(CFG)
    cfg["data_check"]["strict"].update(enabled=True, multiple_testing_alpha=0.05)
    n = cfg["data_check"]["strict"]["min_test_trades"]
    rows = []
    for i in range(14):
        rows += [{"strategy": f"s{i}", "bucket": "b", "model": "m", "set": "test_FULL", "n": n,
                  "expectancy_pct": 21.5 if i == 0 else -5.0, "std_pct": 21.5 / 4.0 * np.sqrt(n),
                  "n_blocks": 12, "t_block": 2.3},
                 {"strategy": f"s{i}", "bucket": "b", "model": "m", "set": "train_FULL", "n": 200,
                  "expectancy_pct": 3.0}]
    plain = copy.deepcopy(rows)
    for r in plain:
        r.pop("n_blocks", None), r.pop("t_block", None)
    assert data_check.decide({}, labels, pd.DataFrame(plain), tiers, 0, ["A"], cfg)["verdict"] == "BUY"
    d = data_check.decide({}, labels, pd.DataFrame(rows), tiers, 0, ["A"], overlap_on(cfg))
    assert d["verdict"] == "NOT YET" and any("12 independent blocks" in i for i in d["info"])


def test_evaluate_and_tier_backtest_report_blocks_when_on():
    df = labelled(n=400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    assert "t_block" not in evaluate(df, tiers, CFG)
    assert evaluate(df, tiers, overlap_on())["n_blocks"].notna().any()
    cfg = overlap_on()
    cfg["signals"]["tiers"]["enabled"] = True
    bt = risk_tiers.backtest(synth_labels().assign(max_multiple_if_held=1.5), TIERS, cfg)
    assert bt["luck"]["overlap_block_days"] == cfg["data_check"]["strict"]["overlap"]["block_days"]
    m = next(iter(next(iter(bt["buckets"].values())).values()))
    assert "t_plain" in m and "n_blocks" in m
