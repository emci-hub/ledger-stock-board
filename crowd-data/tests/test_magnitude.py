import json

import numpy as np
import pandas as pd

from crowd_data import magnitude as MG
from crowd_data.config import load_config


def test_shares_point_in_time_and_class_sum(tmp_path):
    (tmp_path / "store" / "shares").mkdir(parents=True)
    f = [{"end": "2022-03-31", "filed": "2022-05-01", "val": 100}, {"end": "2022-03-31", "filed": "2022-05-01", "val": 50},
         {"end": "2022-06-30", "filed": "2022-08-01", "val": 200}]
    (tmp_path / "store" / "shares" / "X.json").write_text(json.dumps({"facts": f}))
    assert MG.shares_at(tmp_path, "X", "2022-04-01") is None
    assert MG.shares_at(tmp_path, "X", "2022-06-01") == 150.0          # classes of the same filing add up
    assert MG.shares_at(tmp_path, "X", "2022-09-01") == 200.0
    assert MG.shares_at(tmp_path, "NOPE", "2022-09-01") is None


def test_fetch_shares_is_resumable_and_names_missing(tmp_path):
    calls = []

    def get(url):
        calls.append(url)
        return {"units": {"shares": [{"end": "2022-03-31", "filed": "2022-05-01", "val": 7}]}} if "0000000001" in url else None
    got, miss = MG.fetch_shares(tmp_path, ["A", "B", "C"], {"A": 1, "B": 2}, get, "https://x")
    assert got == 1 and len(miss) == 2 and len(calls) == 2
    got2, _ = MG.fetch_shares(tmp_path, ["A", "B", "C"], {"A": 1, "B": 2}, get, "https://x")
    assert got2 == 0 and len(calls) == 2                           # cached: no second call, even for the empty ones


def _events(n, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for k in range(n):
        layer = ["memory", "anchor_chips"][k % 2]
        size = ["small", "large"][(k // 2) % 2]
        mu = {"memory": -4.0, "anchor_chips": 2.0}[layer] * (2 if size == "small" else 1)
        rows.append({"accession": f"a{k}", "ticker": f"T{k % 7}", "tier": "good", "era": "ai_race", "layer": layer, "mcap_usd_b": 5.0 if size == "small" else 200.0,
                     "pre_vol20": float(rng.uniform(1, 3)), "founder_led": False, "day0": pd.Timestamp("2023-01-02") + pd.Timedelta(days=3 * k),
                     "day5_pct": float(mu + rng.normal(0, 0.5)), "day20_pct": 0.0})
    return pd.DataFrame(rows)


def test_conditioning_shrinks_spread_when_groups_explain_size():
    cfg = load_config()
    cfg["driver_lab"]["magnitude"]["train_end"] = "2023-12-31"
    cfg["driver_lab"]["magnitude"]["test_start"] = "2024-01-01"
    cfg["driver_lab"]["magnitude"]["min_group"] = 4
    cfg["driver_lab"]["magnitude"]["min_test_n"] = 20
    e = _events(900)
    e["day0"] = pd.Timestamp("2023-01-02") + pd.to_timedelta(np.arange(900) * 1.2, unit="D")
    r = MG.conditioning_test(e, cfg)["sides"]["good"]
    assert r["n_test"] >= 20 and r["ratio"] < 0.5 and r["rating"] == "green"


def test_conditioning_is_red_when_groups_are_noise():
    cfg = load_config()
    cfg["driver_lab"]["magnitude"].update({"train_end": "2023-12-31", "test_start": "2024-01-01", "min_group": 4, "min_test_n": 20})
    e = _events(900)
    e["day0"] = pd.Timestamp("2023-01-02") + pd.to_timedelta(np.arange(900) * 1.2, unit="D")
    e["day5_pct"] = np.random.default_rng(5).normal(0, 3, len(e))
    assert MG.conditioning_test(e, cfg)["sides"]["good"]["rating"] == "red"


def test_too_few_test_events_never_green():
    cfg = load_config()
    cfg["driver_lab"]["magnitude"].update({"train_end": "2023-12-31", "test_start": "2024-01-01", "min_group": 4, "min_test_n": 5000})
    e = _events(900)
    e["day0"] = pd.Timestamp("2023-01-02") + pd.to_timedelta(np.arange(900) * 1.2, unit="D")
    assert MG.conditioning_test(e, cfg)["sides"]["good"]["rating"] == "yellow"


def test_weighted_quantile_follows_weights():
    v = np.array([0.0, 10.0])
    assert MG.weighted_quantile(v, np.array([1.0, 9.0]), 50) > 5
    assert MG.weighted_quantile(v, np.array([9.0, 1.0]), 50) < 5


def test_beta_to_needs_enough_days():
    x = np.arange(50, dtype=float)
    assert np.isnan(MG.beta_to(x, x, 40, 120, 60))
    r = np.random.default_rng(1).normal(0, 1, 200)
    assert abs(MG.beta_to(2 * r, r, 190, 120, 60) - 2.0) < 1e-6
