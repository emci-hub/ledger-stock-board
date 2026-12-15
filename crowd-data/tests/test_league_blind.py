"""Blind walk-forward: window starts earlier, no peeking still holds, slices flag thin periods, missing data is reported not filled."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from crowd_data import league_blind as LB
from crowd_data.config import load_config

BASE = load_config()


def _cfg():
    c = copy.deepcopy(BASE)
    c["league"]["enabled"] = True
    c["league"]["min_train_rows"] = 60
    c["league"]["bootstrap"] = {"reps": 100, "seed": 1}
    c["league"]["engines"] = ["base_rate", "ridge", "boost", "counted"]
    c["league"]["size"]["engines"] = ["base_rate", "recent_vol", "iv_pct", "dumb_vol", "ridge", "boost", "counted"]
    return c


def _table(n_days=520, tickers=("AAA", "BBB", "CCC"), seed=5):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_days)
    rows = []
    for t in tickers:
        x = rng.normal(size=n_days)
        d = pd.DataFrame({"ticker": t, "date": dates, "y": 1.2 * x + rng.normal(size=n_days), "x1": x, "x2": rng.normal(size=n_days),
                          "recent_move_x": np.abs(rng.normal(size=n_days)), "iv_pct": rng.random(n_days), "iv_missing": 0.0,
                          "last_key": "None", "layer": "x", "era": "e", "talk_n": np.where(dates < "2025-06-01", np.nan, 1.0)})
        d.loc[d.index[-BASE["league"]["horizon"]:], "y"] = np.nan
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def test_blind_start_applies_and_nothing_else_changes():
    cfg = _cfg()
    b = LB.blind_cfg(cfg)
    assert b["league"]["start"] == cfg["league"]["blind"]["start"]
    assert b["league"]["engines"] == cfg["league"]["engines"] and b["league"]["horizon"] == cfg["league"]["horizon"]


def test_blind_run_scores_only_from_blind_start_and_flags_missing():
    cfg = _cfg()
    cfg["league"]["blind"]["start"] = "2025-01-02"
    cfg["league"]["blind"]["audit_columns"] = ["talk_n", "not_a_column"]
    t = _table()
    res = LB.run(t, cfg)
    assert pd.to_datetime(res["direction"]["preds"]["date"]).min() >= pd.Timestamp("2025-01-02")
    av = res["availability"]
    assert av["no_column"] == ["not_a_column"]
    assert av["missing_share"]["talk_n"]["2024"] == 1.0 and av["missing_share"]["talk_n"]["2025"] < 1.0
    assert "too few" in LB.report_md(res, LB.blind_cfg(cfg)) or "Missing-data audit" in res["md"]


def test_blind_no_peek_future_labels_change_nothing():
    cfg = LB.blind_cfg(_cfg())
    cfg["league"]["blind"]["start"] = "2025-01-02"
    cfg["league"]["start"] = "2025-01-02"
    t = _table()
    from crowd_data import league as LG
    p0 = LG.walk_forward(t, cfg)
    sessions = sorted(t["date"].unique())
    k = 400
    h = cfg["league"]["horizon"]
    t2 = t.copy()
    t2.loc[t2["date"] > pd.Timestamp(sessions[k - h]), "y"] *= -9.0
    p1 = LG.walk_forward(t2, cfg)
    a = p0[p0["date"] <= pd.Timestamp(sessions[k])].sort_values(["ticker", "date"]).reset_index(drop=True)
    b = p1[p1["date"] <= pd.Timestamp(sessions[k])].sort_values(["ticker", "date"]).reset_index(drop=True)
    for c in [c for c in a.columns if c.startswith("p_")]:
        np.testing.assert_allclose(a[c].to_numpy(), b[c].to_numpy(), err_msg=c)


def test_thin_slice_says_too_few():
    cfg = _cfg()
    cfg["league"]["blind"]["min_slice_rows"] = 10**9
    preds = pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=30), "y": np.arange(30) - 10.0, "p_base_rate": 0.5, "p_ridge": 0.6})
    rows = LB.slices(preds, cfg, "direction")
    assert all(r.get("note") == "too few, no verdict" for r in rows)
