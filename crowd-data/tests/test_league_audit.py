import pandas as pd

from crowd_data import league_audit as LU
from crowd_data.config import load_config

CFG = load_config()


def _cards():
    return {"graph": {"edges": [
        {"src": "NVDA", "dst": "ORCL", "type": "customer", "status": "unverified", "n": 12},
        {"src": "NVDA", "dst": "AVGO", "type": "competitor", "status": "sec_10k", "n": 20, "lags": [1], "capture_median": 0.4}]}}


def test_edge_coverage_counts_only_measured_sourced_edges_with_enough_events():
    c = LU.edge_coverage(_cards(), ["NVDA", "ORCL", "AVGO", "MRVL"], CFG)
    assert c["edges_between_league_tickers"] == 2 and c["feeding_spill_dose"] == 1
    assert c["followers_that_can_get_a_spill_dose"] == ["AVGO"] and c["tickers_with_any_edge"] == 3


def test_tonight_rows_show_missing_edge_as_zero_cause(tmp_path):
    r = LU.tonight_rows(tmp_path, _cards(), None, "ORCL", ["ORCL", "NVDA", "MRVL"], CFG)
    x = r.set_index("ticker")
    assert x.loc["NVDA", "weight_from"].startswith("hand") and x.loc["MRVL", "edge_to_anchor"] == "NONE" and x.loc["MRVL", "weight_from"] == "missing"


def test_pillar_ranking_finds_the_name_that_drags_the_complex(tmp_path):
    import numpy as np
    rng = np.random.default_rng(2)
    d = pd.bdate_range("2023-01-02", periods=400)
    hub = rng.normal(0, 1, 400)
    hub[::15] *= 6                                           # big days
    ab = pd.DataFrame({"HUB": hub, "A": 0.6 * hub + rng.normal(0, 1, 400), "B": 0.5 * hub + rng.normal(0, 1, 400), "C": rng.normal(0, 1, 400), "D": rng.normal(0, 1, 400)}, index=d) * 0.01
    out = LU.pillar_ranking(ab, None, [{"src": "HUB", "dst": "A", "type": "supplier", "status": "verified"}], CFG, named=["HUB", "C"])
    assert out["ranking"].iloc[0]["ticker"] == "HUB" and out["ranking"].iloc[0]["edges"] == 1
    assert out["coverage"]["named_cover_raw"] > 0
    assert set(out["named_rank"]["ticker"]) == {"HUB", "C"}
