"""Blind both-doors: stated from strictly earlier events only, thin classes say so, k fitted only on earlier scored events."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from crowd_data import league_doors as LD
from crowd_data.config import load_config

BASE = load_config()


def _cfg():
    c = copy.deepcopy(BASE)
    d = c["league"]["blind_doors"]
    d.update({"start": "2025-01-02", "min_prior": 10, "min_n": 20, "k_min_rows": 30, "bootstrap": {"reps": 50, "seed": 1}})
    return c


def _ev(n=300, seed=1, up=0.6):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2024-01-02", periods=n)
    mv = np.where(rng.random(n) < up, 1, -1) * rng.uniform(0.5, 3, n)
    return pd.DataFrame({"cls": "earnings", "ticker": "AAA", "landing": days, "move": mv})


def test_doors_use_only_strictly_earlier_events():
    cfg, ev = _cfg(), _ev()
    r0 = LD.walk_forward(ev, cfg)
    cut = r0["landing"].iloc[len(r0) // 2]
    ev2 = ev.copy()
    ev2.loc[ev2["landing"] >= cut, "move"] *= -5.0       # poison the cut day and everything after
    r1 = LD.walk_forward(ev2, cfg)
    a, b = r0[r0["landing"] < cut].reset_index(drop=True), r1[r1["landing"] < cut].reset_index(drop=True)
    np.testing.assert_allclose(a["p_raw"], b["p_raw"])
    np.testing.assert_allclose(a["p_door"], b["p_door"])
    np.testing.assert_allclose(a["k"], b["k"])


def test_thin_class_gets_no_verdict_and_pooled_row_is_scored():
    cfg = _cfg()
    ev = pd.concat([_ev(300), _ev(18, seed=2).assign(cls="leader_8k", landing=lambda d: d["landing"] + pd.Timedelta(days=500))], ignore_index=True)
    sc = LD.score(LD.walk_forward(ev, cfg), cfg)
    by = {r["cls"]: r for r in sc["rows"]}
    assert by["ALL"]["verdict"] in ("GREEN", "YELLOW", "RED")
    assert by["leader_8k"]["verdict"] == "too few, no verdict"


def test_no_door_without_min_prior():
    cfg = _cfg()
    cfg["league"]["blind_doors"]["min_prior"] = 10**6
    assert LD.walk_forward(_ev(), cfg).empty


def test_k_default_before_enough_rows_then_fitted():
    cfg = _cfg()
    r = LD.walk_forward(_ev(), cfg)
    assert (r["k"].iloc[:5] == cfg["league"]["blind_doors"]["k_default"]).all()
    assert r["k"].iloc[-1] != cfg["league"]["blind_doors"]["k_default"]
