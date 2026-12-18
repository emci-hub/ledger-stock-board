"""Size arms A-E, leak screen, resume == fresh, parity (BLIND-PREREG Amendment 3). Synthetic tables only."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from crowd_data import league_arms as AR
from tests.test_league_blind import _cfg


def _table(n_days=420, tickers=("AAA", "BBB", "CCC"), seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_days)
    rows = []
    for t in tickers:
        vol = np.abs(rng.normal(size=n_days)) + 0.3
        y = rng.normal(size=n_days) * (0.5 + vol)                      # a real, learnable size signal in recent_move_x
        d = pd.DataFrame({"ticker": t, "date": dates, "y": y, "last_key": "None", "layer": "x", "era": "e",
                          "recent_move_x": vol, "prevol20": vol * 2, "volume_x": rng.random(n_days), "iv_pct": rng.random(n_days), "iv_missing": 0.0,
                          "beta_smh": rng.normal(size=n_days), "momentum20": rng.normal(size=n_days), "semis_up": rng.random(n_days),
                          "to_next_earn": rng.integers(1, 60, n_days).astype(float), "since_last": rng.integers(0, 20, n_days).astype(float), "filing_burst": rng.random(n_days), "fil_have": 1.0,
                          "good_p": rng.random(n_days), "bad_p": rng.random(n_days), "net_dose": rng.normal(size=n_days), "talk_n": rng.random(n_days), "p_foo": rng.random(n_days),
                          "spill": rng.normal(size=n_days), "chain_step": rng.random(n_days), "storm": (rng.random(n_days) > 0.9).astype(float), "dead_col": 0.0})
        d.loc[d.index[-5:], "y"] = np.nan
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def _cfg2(tmp_path):
    c = _cfg(tmp_path / "u.csv")
    c["league"]["blind"]["start"] = "2025-03-03"
    c["league"]["arms"]["confirmatory_end"] = "2025-07-31"
    c["league"]["arms"]["block_weeks"] = [1]
    c["league"]["min_train_rows"] = 60
    return c


def test_arm_lists_follow_the_rules(tmp_path):
    cfg = _cfg2(tmp_path)
    t = _table()
    cols = AR.arm_columns(t, cfg)
    assert "talk_n" in cols["A"]                                    # blank only in the early years: kept, held constant until it has values
    assert "storm" not in cols["A"] and "dead_col" not in cols["A"] and "dead_col" in cols["_dead"] and "storm" in cols["_hindsight"]
    assert set(cols["B"]) == set(cfg["league"]["arms"]["vol_only"]) and set(cols["B"]) <= set(cols["C"]) and "to_next_earn" in cols["C"]
    assert not {"good_p", "bad_p", "net_dose", "talk_n", "p_foo"} & set(cols["D"]) and "spill" in cols["D"]
    assert "spill" not in cols["E"] and "chain_step" not in cols["E"] and "good_p" in cols["E"]
    assert AR.list_hash(cols) == AR.list_hash(AR.arm_columns(t, cfg))


def test_poison_feature_made_from_the_future_fails_the_leak_screen(tmp_path):
    cfg = _cfg2(tmp_path)
    t = _table()
    t["poison"] = t["y"].abs().shift(-1).fillna(0) * 0 + t["y"].abs()          # the answer itself (what a feature from the future looks like)
    t["poison_signed"] = t["y"].fillna(0.0) * 1.0
    res = AR.leak_screen(t, ["recent_move_x", "iv_pct", "poison", "poison_signed"], cfg)
    assert not res["passed"] and {r["column"] for r in res["failed"]} == {"poison", "poison_signed"}
    assert AR.leak_screen(t, ["recent_move_x", "iv_pct", "volume_x"], cfg)["passed"]


def test_unfrozen_or_changed_lists_refuse_to_run(tmp_path):
    cfg = _cfg2(tmp_path)
    t = _table()
    cfg["league"]["arms"]["frozen_hash"] = None                                   # the committed config now carries the frozen hash; this test needs it unset
    with pytest.raises(RuntimeError, match="not frozen"):
        AR.run(t, cfg, None)
    cfg["league"]["arms"]["frozen_hash"] = "deadbeef"
    with pytest.raises(RuntimeError, match="changed since"):
        AR.run(t, cfg, None)


def test_resume_equals_fresh_and_loads_from_disk(tmp_path):
    cfg = _cfg2(tmp_path)
    t = _table()
    cols = AR.arm_columns(t, cfg)
    fresh = AR.run_arm(t, cfg, "A", cols["A"], tmp_path)
    again = AR.run_arm(t, cfg, "A", cols["A"], tmp_path)
    assert fresh["fitted"] > 0 and fresh["loaded"] == 0 and again["fitted"] == 0 and again["loaded"] == fresh["fitted"]
    pd.testing.assert_frame_equal(fresh["preds"].reset_index(drop=True), again["preds"].reset_index(drop=True))
    t2 = t.copy()
    t2.loc[t2.index[100], "momentum20"] += 1.0                                     # one changed value in the feature matrix = a new key = nothing reused
    other = AR.run_arm(t2, cfg, "A", cols["A"], tmp_path)
    assert other["loaded"] == 0


def test_full_run_paired_tests_and_report(tmp_path):
    cfg = _cfg2(tmp_path)
    t = _table()
    cfg["league"]["arms"]["frozen_hash"] = AR.list_hash(AR.arm_columns(LB_mask(t, cfg), cfg))
    res = AR.run(t, cfg, tmp_path)
    ab = res["tests"]["A_vs_B"]["block1w"]
    assert ab["n"] > 100 and ab["weeks"] > 5 and set(res["verdict"]) >= {"size_adds_value", "news_adds_value", "scored_model_adds_value"} and "E_vs_C" in res["tests"]
    assert "within_date_auc" in res["diag"]["confirmatory_2025"] and res["diag"]["confirmatory_2025"]["stock_day_check"]["duplicate_rows"] == 0
    assert "Arm A" in res["md"] and "GAP" in res["md"]


def LB_mask(t, cfg):
    from crowd_data import league_blind as LB
    return LB.mask_missing(LB.restrict_universe(t, cfg, cfg["league"]["blind"]["start"])[0])


def test_paired_gain_is_positive_when_a_has_the_signal():
    rng = np.random.default_rng(1)
    d = pd.date_range("2025-01-02", periods=300, freq="B")
    big = (rng.random(300) > 0.75).astype(float)
    base = np.full(300, 0.25)
    good = np.clip(0.25 + 0.5 * (big - 0.25) + rng.normal(0, 0.05, 300), 0.01, 0.99)
    a = pd.DataFrame({"ticker": "X", "date": d, "big": big, "p_base_rate": base, "p_boost": good})
    b = a.assign(p_boost=base)
    cfg = {"league": {"bootstrap": {"reps": 200, "seed": 1}}}
    r = AR.paired(a, b, cfg, 0.0125)
    assert r["skill_gain"] > 0 and r["a_beats_b"] is True
    assert AR.paired(b, a, cfg, 0.0125)["a_beats_b"] is False


def test_murphy_adds_up():
    rng = np.random.default_rng(2)
    p = rng.random(2000)
    o = (rng.random(2000) < p).astype(float)
    m = AR.murphy(p, o)
    assert abs(m["brier"] - (m["reliability"] - m["resolution"] + m["uncertainty"])) < 0.02


def test_parity_reports_correlation_and_brier_difference(tmp_path):
    cfg = _cfg2(tmp_path)
    t = _table(n_days=330, tickers=("AAA", "BBB"))
    cfg["league"]["arms"]["parity"].update({"sections": 2})
    tm = LB_mask(t, cfg)
    p = AR.parity(tm, cfg, cols=AR.arm_columns(tm, cfg)["A"])
    assert p["columns"] == len(AR.arm_columns(tm, cfg)["A"]) and p["sections"] == 2 and -1 <= p["mean_corr"] <= 1 and p["brier_diff_hist_minus_exact"] == p["brier_diff_hist_minus_exact"]
    assert "PASS" in AR.parity_md(p)
