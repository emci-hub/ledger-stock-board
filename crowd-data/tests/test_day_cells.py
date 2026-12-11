import numpy as np
import pandas as pd

from crowd_data import day_cells as DC
from crowd_data.config import load_config


def _day(n=200):
    d = pd.bdate_range("2023-01-02", periods=n)
    rng = np.random.default_rng(1)
    r = rng.normal(0, 1, n)
    return pd.DataFrame({"date": d, "ret": r, "abn": r, "adj_close": 100 + np.cumsum(r)})


def test_extras_columns_and_no_lookahead(tmp_path):
    cfg = load_config()
    day = _day()
    x = DC.extras("ZZZ", day, cfg, tmp_path, pd.Series(0.0, index=day["date"]), None, None, None)
    assert {"log_mcap", "prevol20", "momentum20", "beta_smh", "founder_led", "layer", "spill", "chain_step", "cone_p50_d5"} <= set(x.columns)
    assert np.isnan(x["prevol20"].iloc[5]) and np.isfinite(x["prevol20"].iloc[60])      # needs 10+ prior days
    # run-up on day t uses only days before t
    assert abs(x["momentum20"].iloc[40] - day["abn"].iloc[20:40].sum()) < 1e-9
    assert x["log_mcap"].isna().all()                                                    # no share file = unknown, not zero


def test_chain_and_cone_join_on_event_days():
    cfg = load_config()
    day = _day()
    lh = pd.DataFrame({"ticker": ["ZZZ"], "day0": [day["date"].iloc[50]], "step": ["2_SUBPOENA"]})
    ch = DC.chain_table(lh, None)
    cone = pd.DataFrame({"ticker": ["ZZZ"], "day0": [day["date"].iloc[80]], "cone_p50_d5": [1.5]})
    import tempfile, pathlib
    x = DC.extras("ZZZ", day, cfg, pathlib.Path(tempfile.mkdtemp()), None, None, ch, cone)
    assert x["chain_step"].iloc[50] == 2 and x["chain_recent"].iloc[53] == 3 and np.isnan(x["chain_step"].iloc[49])
    assert x["cone_p50_d5"].iloc[80] == 1.5 and np.isnan(x["cone_p50_d5"].iloc[90])


def test_cone_median_uses_closed_cases_only():
    cfg = load_config()
    rows = [{"ticker": f"T{k}", "day0": pd.Timestamp("2023-01-02") + pd.Timedelta(days=40 * k), "pool": "P", "tier": "good", "era": "ai_race", "day5_pct": float(k)} for k in range(12)]
    out = DC.cone_medians(pd.DataFrame(rows), cfg)
    assert out["cone_p50_d5"].iloc[:5].isna().all() and out["cone_p50_d5"].iloc[5] == 2.0      # needs 5 closed earlier cases
    assert out["cone_p50_d5"].iloc[11] == 5.0


def test_audit_marks_parked_and_outputs_red_and_unlinked_red():
    cfg = load_config()
    cols = {c for _, cs, _, _, _ in DC.FACTORS for c in cs}
    df = pd.DataFrame({c: [1.0, 2.0] for c in cols | {"talk_missing", "reco_missing", "iv_missing", "pcr_missing", "vol_have", "surprise_missing", "semis_up", "to_next_earn", "layer", "p_X"}})
    df["layer"] = "memory"
    df["chain_recent"], df["cone_p50_d5"], df["spill"] = [1.0, np.nan], [np.nan, np.nan], [0.1, 0.2]
    rows = {r["factor"]: r for r in DC.audit(df, cols | {"layer_memory"}, cfg)}
    assert rows["Company layer"]["linked"]
    assert rows["Valuation (P/S, P/E)"]["rating"] == "red" and not rows["Valuation (P/S, P/E)"]["linked"]
    assert rows["Signal vs options"]["rating"] == "red"
    assert rows["Chain step (legal ladder, leader exit)"]["linked"] and rows["Chain step (legal ladder, leader exit)"]["coverage"] == 0.5
    assert rows["Key-person (founder-led)"]["rating"] != "green"
    nolink = {r["factor"]: r for r in DC.audit(df, set(), cfg)}
    assert nolink["Jumpiness (pre-event volatility)"]["rating"] == "red"
