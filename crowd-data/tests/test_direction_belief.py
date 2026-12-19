import numpy as np
import pandas as pd

from crowd_data import direction_belief as DB


def bars(n=700, drift=0.0006, vol=0.015, seed=1):
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(drift + vol * r.standard_normal(n)))
    return pd.DataFrame({"date": pd.bdate_range("2024-01-01", periods=n), "close": c})


def test_belief_is_near_base_rate_capped_and_model_adds_nothing():
    B = {t: bars(seed=i, drift=0.0006) for i, t in enumerate(["A", "B", "C", "D"])}
    b = DB.beliefs(B, list(B))
    assert 0.5 < b["pooled"] < 0.7
    for v in b["by_ticker"].values():
        assert 0.40 <= v["p_up"] <= 0.60 and v["model_adj"] == 0.0 and v["lo"] <= v["p_up"] <= v["hi"]
        assert abs(v["p_up"] - b["pooled"]) < 0.08            # shrunk toward the pooled rate
    assert "AUC 0.498" in b["model_note"]


def test_ledger_is_append_only_graded_after_five_sessions_and_never_edits_a_guess(tmp_path):
    B = {t: bars(n=300, seed=i) for i, t in enumerate(["A", "B"])}
    cut = {t: x.iloc[:-6].copy() for t, x in B.items()}           # as of 6 sessions ago
    bel = DB.beliefs(cut, ["A", "B"])
    assert DB.record(tmp_path, bel, cut, "t0") == 2
    assert DB.record(tmp_path, bel, cut, "t0b") == 0             # same feature date: not stored twice
    first = pd.read_parquet(DB._file(tmp_path)).copy()
    assert DB.grade(tmp_path, cut, "g0") == 0                    # answer not in the prices yet
    assert DB.grade(tmp_path, B, "g1") == 2
    after = pd.read_parquet(DB._file(tmp_path))
    assert list(after["p_up"]) == list(first["p_up"]) and list(after["made_at"]) == ["t0", "t0"]
    d = pd.Timestamp(first["feature_date"][0]); c = B["A"].set_index("date")["close"]; pos = c.index.get_loc(d)
    assert after.loc[0, "y_up"] == float(c.iloc[pos + 5] > c.iloc[pos])


def test_scoreboard_empty_says_so_and_beta_stays(tmp_path):
    s = DB.scoreboard(tmp_path)
    assert s["graded"] == 0 and s["beta"] is True and s["promoted"] is False


def test_scoreboard_uses_base_rate_and_always_up_not_just_a_coin_and_never_promotes_early(tmp_path):
    rng = np.random.default_rng(3)
    n = 400
    d = pd.DataFrame({"ticker": [f"T{i % 20}" for i in range(n)], "feature_date": [str(x.date()) for x in pd.bdate_range("2025-01-01", periods=n)], "made_at": "m",
                      "p_up": 0.54, "p_pool": 0.54, "base_own": 0.54, "lo": 0.48, "hi": 0.6, "y_up": (rng.random(n) < 0.54).astype(float), "graded_at": "g"})
    f = DB._file(tmp_path); f.parent.mkdir(parents=True); d.to_parquet(f, index=False)
    s = DB.scoreboard(tmp_path)
    assert s["graded"] == n and 0.4 < s["always_up_rate"] < 0.7 and "brier_base" in s and "brier_coin" in s
    assert s["promoted"] is False and s["beta"] is True          # a belief equal to the base rate has no skill over it
    assert s["promotion"]["met"] is False
    few = d.head(30); few.to_parquet(f, index=False)
    assert DB.scoreboard(tmp_path)["promotion"]["enough_windows"] is False


def test_wilson_band_is_sane():
    lo, hi = DB.wilson(54, 100)
    assert 0.44 < lo < 0.54 < hi < 0.64
