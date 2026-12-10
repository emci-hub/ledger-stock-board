"""Edge Method v2 chunk 4b: alpha vs SMH/QQQ, bull-run flag, buy-and-hold, BETA verdict (dial benchmark off)."""
import numpy as np
import pandas as pd
import pytest

from crowd_data.edge_v2 import bench as B

from edge_v2_fixtures import cfg_on, stock


def setup(beta=1.0, alpha=0.0, only_bull=False, seed=0):
    rng = np.random.default_rng(seed)
    smh = stock(n=1900, seed=11, vol=0.015)
    qqq = stock(n=1900, seed=12, vol=0.012)
    spy = stock(n=1900, seed=13, vol=0.01)
    s = B.adj_series(smh)
    dates = smh["date"][smh["date"] >= "2021-01-01"].iloc[:-30:10]
    rows = []
    for d in dates:
        x = smh["date"][smh["date"] > d].iloc[9]
        m = B.window_ret(s, d, x)
        bull = d.year >= 2023
        for i in range(10):
            a = alpha if (bull or not only_bull) else -alpha
            rows.append({"entry_date": d, "exit_date": x, "side": "CALL", "group": "ai_core" if i < 5 else "control",
                         "ret_full": a + beta * m + rng.normal(0, 2)})
    tr = pd.DataFrame(rows)
    tr = tr[tr["exit_date"] <= "2025-11-30"]
    return tr, {"SMH": smh, "QQQ": qqq, "SPY": spy}


def test_pure_beta_has_no_alpha_and_real_alpha_clears():
    c = cfg_on("benchmark")
    tr, bench = setup(beta=1.0, alpha=0.0)
    r = B.run(tr, bench, c, bar=3.0)
    assert r["beta_smh"] == pytest.approx(1.0, abs=0.1) and not r["alpha_clears_bar"]
    tr, bench = setup(beta=1.0, alpha=2.0)
    r = B.run(tr, bench, c, bar=3.0)
    assert r["alpha"] == pytest.approx(2.0, abs=0.4) and r["alpha_clears_bar"]
    assert r["strategy"]["share_days_invested"] > 0.9 and set(r["buy_hold"]) == {"QQQ", "SMH"}
    assert r["buy_hold"]["SMH"]["max_drawdown_pct"] < 0


def test_bull_run_artifact_and_beta_verdict():
    c = cfg_on("benchmark")
    tr, bench = setup(beta=0.0, alpha=3.0, only_bull=True)
    r = B.run(tr, bench, c, bar=3.0)
    assert r["regimes"]["without 2023-25"]["mean"] < 0 and r["bull_run_artifact"]
    tr.loc[tr["group"] == "control", "ret_full"] = -1.0
    tr.loc[tr["group"] == "ai_core", "ret_full"] = 1.0 + np.random.default_rng(1).normal(0, 3, (tr["group"] == "ai_core").sum())
    r = B.run(tr, bench, c, bar=30.0)
    assert r["beta_verdict"].startswith("BETA")


def test_window_ret_missing_is_null():
    s = pd.Series([100.0, 110.0], index=pd.to_datetime(["2021-01-04", "2021-01-05"]))
    assert B.window_ret(s, "2021-01-04", "2021-01-05") == pytest.approx(10.0)
    assert np.isnan(B.window_ret(s, "2021-01-04", "2021-01-06"))
