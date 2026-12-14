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
