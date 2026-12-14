"""League table (step 1 of linking): walk-forward, no peeking, same rows for every engine. Thresholds come from config, never copied here."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import league as LG
from crowd_data.config import load_config

BASE = load_config()


def _cfg(**over):
    cfg = copy.deepcopy(BASE)
    cfg["league"]["enabled"] = True
    cfg["league"]["min_train_rows"] = 60
    cfg["league"]["bootstrap"] = {"reps": 200, "seed": 1}
    cfg["league"]["engines"] = ["base_rate", "ridge", "boost", "counted"]
    cfg["league"].update(over)
    return cfg


def _table(n_days=420, tickers=("AAA", "BBB", "CCC"), signal=1.5, seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_days)
    rows = []
    for t in tickers:
        x = rng.normal(size=n_days)
        key = np.where(rng.random(n_days) < 0.25, "('earnings', 'bad')", "None")
        y = signal * x + rng.normal(size=n_days)
        d = pd.DataFrame({"ticker": t, "date": dates, "y": y, "x1": x, "x2": rng.normal(size=n_days), "last_key": key, "layer": "x", "era": "e"})
        d.loc[d.index[-BASE["league"]["horizon"]:], "y"] = np.nan   # the newest rows have no outcome yet
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def _start(table, k=250):
    return str(sorted(table["date"].unique())[k])[:10]


def test_no_peek_future_and_embargo_labels_change_nothing():
    t = _table()
    cfg = _cfg(start=_start(t), refit_every=5)
    p0 = LG.walk_forward(t, cfg)
    sessions = sorted(t["date"].unique())
    d = pd.Timestamp(sessions[300])
    h = cfg["league"]["horizon"]
    t2 = t.copy()
    t2.loc[t2["date"] > pd.Timestamp(sessions[300 - h]), "y"] *= -7.0   # poison every label that was not yet known at d (future AND the embargo window)
    p1 = LG.walk_forward(t2, cfg)
    a = p0[p0["date"] <= d].sort_values(["ticker", "date"]).reset_index(drop=True)
    b = p1[p1["date"] <= d].sort_values(["ticker", "date"]).reset_index(drop=True)
    for c in [c for c in a.columns if c.startswith("p_")]:
        np.testing.assert_allclose(a[c].to_numpy(), b[c].to_numpy(), err_msg=c)


def test_every_engine_scores_the_same_rows():
    t = _table()
    cfg = _cfg(start=_start(t))
    p = LG.walk_forward(t, cfg)
    cols = [c for c in p.columns if c.startswith("p_")]
    assert len(cols) == 4 and p[cols].notna().all().all()
    assert p["y"].notna().all()                      # only rows whose outcome is known are scored
    assert p["date"].min() >= pd.Timestamp(cfg["league"]["start"])


def test_real_signal_beats_base_rate_and_noise_does_not():
    cfg = _cfg(start=_start(_table()))
    res = LG.run(_table(signal=1.5), cfg)
    by = {r["engine"]: r for r in res["table"]}
    assert by["base_rate"]["brier_skill"] == pytest.approx(0.0)
    assert by["ridge"]["brier_skill"] > 0 and by["ridge"]["verdict"] == "GREEN"
    noise = LG.run(_table(signal=0.0, seed=9), cfg)
    assert {r["engine"]: r for r in noise["table"]}["ridge"]["verdict"] != "GREEN"


def test_counted_abstains_on_no_event_and_thin_cells():
    t = _table()
    cfg = _cfg(start=_start(t), min_cell_n=10**6)
    p = LG.walk_forward(t, cfg)
    assert p["abstain_counted"].all()
    np.testing.assert_allclose(p["p_counted"], p["p_base_rate"])
    cfg2 = _cfg(start=_start(t), min_cell_n=30)
    p2 = LG.walk_forward(t, cfg2)
    assert p2.loc[p2["last_key"] == "None", "abstain_counted"].all()
    assert (~p2["abstain_counted"]).any()


def test_undecided_when_too_few_rows():
    t = _table()
    cfg = _cfg(start=_start(t, 400), min_n=10**6)
    res = LG.run(t, cfg)
    assert all(r["verdict"] == "UNDECIDED" for r in res["table"] if r["engine"] != "base_rate")


def test_bonferroni_divides_alpha_by_engines_compared():
    t = _table()
    cfg = _cfg(start=_start(t))
    res = LG.run(t, cfg)
    assert res["alpha_each"] == pytest.approx(cfg["league"]["alpha"] / 3)   # ridge, boost, counted (base_rate is the bar, not compared)


def test_overlap_identical_engines_correlate_one():
    p = pd.DataFrame({"p_a": [0.3, 0.6, 0.7, 0.4], "p_b": [0.3, 0.6, 0.7, 0.4], "p_c": [0.7, 0.4, 0.3, 0.6]})
    ov = LG.overlap(p, ["a", "b", "c"], 0.58, 0.42)
    assert ov["corr"].loc["a", "b"] == pytest.approx(1.0) and ov["corr"].loc["a", "c"] < 0


def test_refuses_when_dial_is_off():
    cfg = _cfg(start=_start(_table()))
    cfg["league"]["enabled"] = False
    with pytest.raises(PermissionError):
        LG.run(_table(), cfg, require_enabled=True)


def test_report_says_plainly_what_it_is():
    t = _table()
    res = LG.run(t, _cfg(start=_start(t)))
    md = LG.report_md(res)
    assert "measurement only" in md.lower() and "base rate" in md.lower()


# ---------------- Amendment 1: SIZE and TRUST ----------------
def _size_cfg(table, **over):
    cfg = _cfg(start=_start(table))
    cfg["league"]["size"]["engines"] = ["base_rate", "recent_vol", "ridge", "counted"]
    cfg["league"]["size"]["bench"] = "recent_vol"        # the Amendment 1 engine set; Amendment 2 tests use _size_cfg2 and the config's own bench
    cfg["league"]["size"].update(over)
    return cfg


def _size_table(strength=2.0, seed=5, n_days=420, tickers=("AAA", "BBB", "CCC")):
    """|y| scales with the column absx (a real size driver); recent_move_x is pure noise (so volatility persistence has nothing)."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_days)
    rows = []
    for t in tickers:
        absx = np.abs(rng.normal(size=n_days))
        y = rng.normal(size=n_days) * (0.4 + strength * absx)
        d = pd.DataFrame({"ticker": t, "date": dates, "y": y, "absx": absx, "recent_move_x": rng.random(n_days),
                          "last_key": "None", "layer": "x", "era": "e"})
        d.loc[d.index[-BASE["league"]["horizon"]:], "y"] = np.nan
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def test_size_no_peek_threshold_and_predictions_use_only_known_rows():
    t = _size_table()
    cfg = _size_cfg(t)
    p0 = LG.walk_forward_size(t, cfg)
    sessions = sorted(t["date"].unique())
    d = pd.Timestamp(sessions[300])
    h = cfg["league"]["horizon"]
    t2 = t.copy()
    t2.loc[t2["date"] > pd.Timestamp(sessions[300 - h]), "y"] *= 9.0   # poison what was not yet known at d: the big-move cut and every guess must not move
    p1 = LG.walk_forward_size(t2, cfg)
    a = p0[p0["date"] <= d].sort_values(["ticker", "date"]).reset_index(drop=True)
    b = p1[p1["date"] <= d].sort_values(["ticker", "date"]).reset_index(drop=True)
    for c in [c for c in a.columns if c.startswith("p_")] + ["thr"]:
        np.testing.assert_allclose(a[c].to_numpy(), b[c].to_numpy(), err_msg=c)


def test_size_real_driver_beats_base_rate_and_adds_over_recent_vol():
    t = _size_table()
    res = LG.run_size(t, _size_cfg(t))
    by = {r["engine"]: r for r in res["table"]}
    assert by["ridge"]["brier_skill"] > 0 and by["ridge"]["verdict"] == "GREEN"
    assert by["ridge"]["adds_over_bench"] is True                          # recent_move_x is noise, so the real driver adds over it
    assert by["recent_vol"]["verdict"] != "GREEN"
    assert by["ridge"]["top_hit_share"] > by["ridge"]["base_share"]
    assert res["alpha_each"] == pytest.approx(BASE["league"]["alpha"] / (BASE["league"]["alpha_families"] * 3))


def test_size_pure_noise_is_not_green():
    t = _size_table(strength=0.0, seed=11)
    res = LG.run_size(t, _size_cfg(t))
    assert all(r["verdict"] != "GREEN" for r in res["table"])


def test_size_engine_that_only_repeats_recent_vol_adds_nothing():
    rng = np.random.default_rng(2)
    t = _size_table()
    t["recent_move_x"] = np.abs(t["absx"] + rng.normal(scale=0.05, size=len(t)))   # now volatility persistence carries the whole signal
    res = LG.run_size(t, _size_cfg(t))
    by = {r["engine"]: r for r in res["table"]}
    assert by["recent_vol"]["brier_skill"] > 0
    assert by["ridge"]["adds_over_bench"] is False


def _trust_inputs(strength=0.45, n_days=520, seed=4, tickers=("AAA", "BBB", "CCC", "DDD")):
    """The lean is right more often when zf is high. dir_preds carries p_ridge and p_base_rate like the direction table does."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_days)
    rows = []
    for t in tickers:
        zf = rng.normal(size=n_days)
        p = 0.5 + rng.normal(scale=0.03, size=n_days)
        lean_up = p >= 0.5
        right = rng.random(n_days) < (0.5 + strength * (zf > 0))
        y = np.where(right == lean_up, 1.0, -1.0) * (0.5 + rng.random(n_days))
        rows.append(pd.DataFrame({"ticker": t, "date": dates, "y": y, "zf": zf, "p_ridge": p, "p_base_rate": 0.5}))
    full = pd.concat(rows, ignore_index=True)
    table = full[["ticker", "date", "y", "zf"]].assign(last_key="None", layer="x", era="e")
    dirp = full[["ticker", "date", "y", "p_ridge", "p_base_rate"]]
    dirp = dirp[dirp["date"] >= pd.Timestamp(_start(table, 200))].reset_index(drop=True)
    return table, dirp


def _trust_cfg(table):
    cfg = _cfg(start=_start(table, 200))
    cfg["league"]["trust"]["min_meta_rows"] = 200
    return cfg


def test_trust_meta_finds_when_the_lean_is_right_and_beats_own_confidence():
    table, dirp = _trust_inputs()
    res = LG.run_trust(table, dirp, _trust_cfg(table))
    by = {r["engine"]: r for r in res["table"]}
    assert by["meta"]["auc"] > 0.6 and by["meta"]["verdict"] == "GREEN"
    assert by["meta"]["beats_own_confidence"] is True
    assert by["meta"]["top_lift"] > 0
    assert by["own_confidence"]["verdict"] != "GREEN"
    assert res["n_rows"] < len(dirp)                                         # warm-up rows are not scored


def test_trust_no_peek_and_nothing_when_the_lean_is_a_coin_flip():
    table, dirp = _trust_inputs()
    cfg = _trust_cfg(table)
    p0 = LG.walk_forward_trust(table, dirp, cfg)
    sessions = sorted(table["date"].unique())
    cut = pd.Timestamp(sessions[420])
    h = cfg["league"]["horizon"]
    d2 = dirp.copy()
    d2.loc[d2["date"] > pd.Timestamp(sessions[420 - h]), "y"] *= -1.0         # flip every outcome not yet known at `cut`
    p1 = LG.walk_forward_trust(table, d2, cfg)
    a = p0[p0["date"] <= cut].sort_values(["ticker", "date"]).reset_index(drop=True)
    b = p1[p1["date"] <= cut].sort_values(["ticker", "date"]).reset_index(drop=True)
    np.testing.assert_allclose(a["p_meta"].to_numpy(), b["p_meta"].to_numpy())
    coin_t, coin_d = _trust_inputs(strength=0.0, seed=8)
    res = LG.run_trust(coin_t, coin_d, _trust_cfg(coin_t))
    assert {r["engine"]: r for r in res["table"]}["meta"]["verdict"] != "GREEN"


def test_size_and_trust_refuse_when_dial_is_off():
    t = _size_table()
    cfg = _size_cfg(t)
    cfg["league"]["enabled"] = False
    with pytest.raises(PermissionError):
        LG.run_size(t, cfg, require_enabled=True)
    table, dirp = _trust_inputs()
    cfg2 = _trust_cfg(table)
    cfg2["league"]["enabled"] = False
    with pytest.raises(PermissionError):
        LG.run_trust(table, dirp, cfg2, require_enabled=True)


def test_reports_name_the_question_and_the_benchmark():
    t = _size_table()
    md = LG.report_md(LG.run_size(t, _size_cfg(t)))
    assert "SIZE" in md and "recent volatility" in md.lower() and "measurement only" in md.lower()
    table, dirp = _trust_inputs()
    md2 = LG.report_md(LG.run_trust(table, dirp, _trust_cfg(table)))
    assert "TRUST" in md2 and "own confidence" in md2.lower()


# ---------------- Amendment 2: dumb baselines, calibration, coverage, sniper ----------------
def _size_cfg2(table, **over):
    cfg = _size_cfg(table)
    cfg["league"]["size"]["engines"] = ["base_rate", "recent_vol", "iv_pct", "dumb_vol", "ridge", "counted"]
    cfg["league"]["size"]["bench"] = BASE["league"]["size"]["bench"]
    cfg["league"]["size"].update(over)
    return cfg


def _size_table2(**kw):
    t = _size_table(**kw)
    rng = np.random.default_rng(21)
    t["iv_pct"] = rng.random(len(t))
    t["iv_missing"] = 0.0
    return t


def test_size_has_the_dumb_volatility_baselines_and_bench_is_dumb_vol():
    t = _size_table2()
    cfg = _size_cfg2(t)
    assert cfg["league"]["size"]["bench"] == "dumb_vol"
    res = LG.run_size(t, cfg)
    by = {r["engine"]: r for r in res["table"]}
    assert {"recent_vol", "iv_pct", "dumb_vol"} <= set(by)
    assert by["ridge"]["adds_over_bench"] is True            # noise baselines: the real driver adds over them
    assert by["dumb_vol"]["adds_over_bench"] is None


def test_iv_baseline_that_carries_the_signal_stops_ridge_adding():
    t = _size_table2()
    t["iv_pct"] = np.clip(t["absx"] / 4.0 + np.random.default_rng(1).normal(scale=0.01, size=len(t)), 0, 1)   # IV percentile now carries the size signal
    res = LG.run_size(t, _size_cfg2(t))
    by = {r["engine"]: r for r in res["table"]}
    assert by["dumb_vol"]["brier_skill"] > 0 and by["iv_pct"]["brier_skill"] > 0
    assert by["ridge"]["adds_over_bench"] is False


def test_calibration_bins_and_ece():
    rng = np.random.default_rng(0)
    p = rng.random(20000)
    good = (rng.random(20000) < p).astype(float)
    bad = (rng.random(20000) < 0.5).astype(float)                  # p says 0.9 but only half happen
    g = LG.calibration(p, good, 10)
    b = LG.calibration(np.full(20000, 0.9), bad, 10)
    assert g["ece"] < 0.03 and b["ece"] > 0.3
    assert len(g["bins"]) == 10 and set(g["bins"][0]) >= {"mean_p", "rate", "n"}


def test_every_row_reports_coverage_calibration_and_counted_coverage_is_below_one():
    t = _size_table2()
    res = LG.run_size(t, _size_cfg2(t))
    by = {r["engine"]: r for r in res["table"]}
    assert all("ece" in r and "coverage" in r for r in res["table"])
    assert by["ridge"]["coverage"] == 1.0 and by["counted"]["coverage"] == 0.0


def _sniper_table(win=True, seed=7):
    """A rare event key that is nearly always followed by a big move (win) or by nothing special (no win); the rest is noise."""
    rng = np.random.default_rng(seed)
    n = 520
    dates = pd.bdate_range("2025-01-02", periods=n)
    rows = []
    for t in ("AAA", "BBB", "CCC", "DDD", "EEE"):
        ev = rng.random(n) < 0.08
        y = rng.normal(size=n)
        if win:
            y = np.where(ev, np.sign(rng.normal(size=n)) * (6 + rng.random(n)), y)
        d = pd.DataFrame({"ticker": t, "date": dates, "y": y, "x1": rng.normal(size=n), "last_key": np.where(ev, "('earnings', 'bad')", "None"), "layer": "x", "era": "e"})
        d.loc[d.index[-BASE["league"]["horizon"]:], "y"] = np.nan
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def test_sniper_wins_only_on_its_own_called_days_when_it_really_has_something():
    t = _sniper_table(win=True)
    cfg = _size_cfg2(t)
    cfg["league"]["min_n"] = 10
    res = LG.run_size(t, cfg)
    sn = res["sniper"]
    assert sn["n_active"] > 0 and sn["coverage"] < 0.2            # it speaks rarely
    assert sn["skill_active"] > 0 and sn["verdict"] == "SNIPER WINS"
    assert sn["n_active"] == int((~res["preds"]["abstain_counted"]).sum())   # graded ONLY on the days it called


def test_sniper_no_edge_and_no_calls_are_said_plainly():
    t = _sniper_table(win=False)
    cfg = _size_cfg2(t)
    cfg["league"]["min_n"] = 10
    assert LG.run_size(t, cfg)["sniper"]["verdict"] != "SNIPER WINS"
    cfg2 = _size_cfg2(t)
    cfg2["league"]["min_cell_n"] = 10**6
    assert LG.run_size(t, cfg2)["sniper"]["verdict"] == "NO CALLS"


def test_direction_sniper_exists_and_reports_hit_rate_vs_base_rate_on_the_same_days():
    t = _sniper_table(win=True)
    cfg = _cfg(start=_start(t), min_n=10)
    cfg["league"]["engines"] = ["base_rate", "ridge", "counted"]
    sn = LG.run(t, cfg)["sniper"]
    assert {"n_active", "skill_active", "lean_hit", "base_lean_hit", "verdict"} <= set(sn)


def test_report_shows_the_sniper_line_and_calibration():
    t = _size_table2()
    md = LG.report_md(LG.run_size(t, _size_cfg2(t)))
    assert "sniper" in md.lower() and "calibration" in md.lower() and "coverage" in md.lower()
