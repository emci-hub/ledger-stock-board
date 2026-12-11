import numpy as np
import pandas as pd

from crowd_data import case_paths as CP
from crowd_data.config import load_config


def _cfg():
    return load_config()


def test_path_is_cumulative_after_day0_and_reversed_before():
    abn = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])
    p = CP.path_of(abn, 3, 2, 3)           # offsets -2..+3
    assert p == [-3.0, 0.0, 4.0, 9.0, 15.0, 22.0]


def test_path_none_when_window_outside_or_gap():
    abn = np.array([1.0, np.nan, 3.0, 4.0, 5.0, 6.0])
    assert CP.path_of(abn, 1, 1, 2) is None
    assert CP.path_of(abn, 4, 1, 3) is None


def test_stats_recovery():
    p = [0.0] * 6 + [-2.0, -1.0, 0.5, 1.0]            # pre=5: after = day0..day4
    s = CP.stats_of(p, 5)
    assert s["max_drawdown_pct"] == -2.0 and s["recovery_days"] == 2 and s["day0_pct"] == 0.0


def _paths(n, tier="confirmed", day0="2024-01-02"):
    rows = []
    for k in range(n):
        rows.append({"ticker": f"T{k}", "accession": f"a{k}", "day0": pd.Timestamp(day0) - pd.Timedelta(days=100 + k), "pool": "P", "tier": tier, "era": "ai_race",
                     "path": [0.0] * 5 + [float(j) * (1 + k % 3) for j in range(21)], "day0_pct": 1.0, "day5_pct": 5.0, "day20_pct": 20.0, "max_drawdown_pct": 0.0,
                     "category": "X", "grade": 9.0, "iv_change_5d": 1.1, "volume_x": 2.0, "regime": "none"})
    return pd.DataFrame(rows)


def test_cone_needs_cases_and_excludes_own_ticker_and_open_cases():
    cfg = _cfg()
    cfg["driver_lab"]["case_paths"]["cone_min_cases"] = 5
    few = CP.cone(_paths(3), "P", "confirmed", "ai_race", "ZZ", "2024-01-02", cfg)
    assert few["n"] == 3 and not few.get("bands")
    ok = CP.cone(_paths(8), "P", "confirmed", "ai_race", "T0", "2024-01-02", cfg)
    assert ok["n"] == 7 and ok["thin"] and set(ok["bands"]) == {"p25", "p50", "p75"} and len(ok["bands"]["p50"]) == 21
    open_ = CP.cone(_paths(8), "P", "confirmed", "ai_race", "ZZ", "2023-09-01", cfg)      # cases not closed before this event
    assert open_["n"] < 8


def test_mismatch_rules():
    assert "unknown" in CP.mismatch(-1.0, None)
    assert "calmer" in CP.mismatch(-1.0, 0.1)
    assert "priced in" in CP.mismatch(-1.0, 0.9)
    assert "not trusting" in CP.mismatch(1.0, 0.9)
    assert "no clear" in CP.mismatch(0.0, 0.5)


def test_proof_same_vs_wide():
    cfg = _cfg()
    ex = _paths(5).assign(role="CEO", kind="SURPRISE", day5_pct=-5.0)
    out = CP.proof(_paths(5), ex, cfg)
    assert out["status"] == "ok" and out["exit_cases"] == 5 and out["verdict"].startswith("SAME")
    ex2 = ex.assign(day5_pct=[-9.0, 8.0, -1.0, 12.0, -7.0])
    assert CP.proof(_paths(5), ex2, cfg)["verdict"].startswith("WIDE")
    assert CP.proof(_paths(5), None, cfg)["status"] == "no cases available"


def test_sample_timeline_marks_missing_steps():
    cfg = _cfg()
    cfg["driver_lab"]["case_paths"]["sample_window"] = ["2026-11-01", "2026-12-31"]
    fil = pd.DataFrame([{"accession": "n1", "filed": "2026-12-04", "form": "NT 10-Q", "items": ""}])
    out = CP.sample_timeline("NVDA", fil, lambda *a: None, None, pd.DataFrame(), None, None, None, cfg)
    assert any(e["found"] for e in out["events"])
    assert any(e["status"].startswith("not in data") for e in out["events"])
