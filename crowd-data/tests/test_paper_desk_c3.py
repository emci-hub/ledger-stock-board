"""Paper desk C3: seed + shadow challengers are trained once on history up to seed_end, frozen, never refit."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from crowd_data import paper_models as PM
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

CFG = load_config()
M = PM.settings(CFG)


def _table(n=1200, seed=1, poison_after=None):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=pd.Timestamp(M["seed_end"]) + pd.Timedelta(days=200), periods=n)
    x = rng.normal(size=n)
    y = x * 1.5 + rng.normal(size=n)
    df = pd.DataFrame({"ticker": "NVDA", "date": dates, "y": y, "good_p": x, "bad_p": rng.normal(size=n), "size_missing": 0.0})
    if poison_after is not None:       # flip the label after the seed date: it must change nothing
        df.loc[df["date"] > pd.Timestamp(poison_after), "y"] *= -1
    return df


def test_features_exclude_meta_and_label():
    f = PM.feature_columns(_table(), M)
    assert "y" not in f and "ticker" not in f and "date" not in f and "good_p" in f


def test_seed_uses_only_rows_up_to_seed_end(tmp_path):
    a = PM.fit_seed(_table(), CFG, tmp_path / "a")
    b = PM.fit_seed(_table(poison_after=M["seed_end"]), CFG, tmp_path / "b")
    assert [m.train_hash for m in a] == [m.train_hash for m in b]
    t = _table()
    assert np.allclose(a[0].predict(t), b[0].predict(t))


def test_seed_learns_the_signal_and_counted_is_the_base_rate(tmp_path):
    models = {m.id: m for m in PM.fit_seed(_table(), CFG, tmp_path)}
    t = _table(seed=2)
    p = models["seed_ridge"].predict(t)
    assert np.corrcoef(p, t["good_p"])[0, 1] > 0.5
    c = models["shadow_counted"].predict(t)
    assert np.allclose(c, c[0]) and 0.3 < c[0] < 0.7


def test_frozen_seed_is_never_overwritten(tmp_path):
    PM.fit_seed(_table(), CFG, tmp_path)
    with pytest.raises(FileExistsError):
        PM.fit_seed(_table(seed=9), CFG, tmp_path)


def test_too_little_history_refuses(tmp_path):
    with pytest.raises(ValueError):
        PM.fit_seed(_table(n=M["min_train_rows"] // 4), CFG, tmp_path)


def test_seats_written_live_then_shadows_and_reload_matches(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    models = PM.fit_seed(_table(), CFG, tmp_path / "m", ledger=L)
    seats = L.seats().set_index("model_id")["seat"].to_dict()
    assert seats[M["live_seat"]] == "live"
    assert all(v == "shadow" for k, v in seats.items() if k != M["live_seat"]) and len(seats) == len(models)
    t = _table()
    again = PM.load_seed(tmp_path / "m", "seed_ridge")
    assert np.allclose(again.predict(t), models[0].predict(t))


def test_calibration_perfect_and_empty():
    r = PM.calibration([0.0, 1.0, 1.0, 0.0], [0, 1, 1, 0], M["calibration_bins"])
    assert r["brier"] == 0.0 and r["n"] == 4
    assert PM.calibration([], [], 10)["brier"] is None
