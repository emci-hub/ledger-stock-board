import copy

import pandas as pd

from crowd_data import league_guesses as GS
from tests.test_league import _cfg, _table


def _c():
    c = _cfg()
    c["league"]["start"] = "2026-01-01"
    c["league"]["guesses"] = {**copy.deepcopy(c["league"]["guesses"]), "min_graded": 3, "engines": ["base_rate", "ridge", "boost", "dumb_vol"]}
    return c


def _morning(t):
    return (pd.to_datetime(t["date"]).max() + pd.offsets.BDay(1)).tz_localize("UTC") + pd.Timedelta(hours=13)       # 08:00 ET on the session after the table's newest day


def test_every_guess_is_stored_append_only_and_unknown_labels_never_used(tmp_path):
    c = _c()
    t = _table()
    newest = pd.to_datetime(t["date"]).max()
    now = pd.Timestamp("2026-12-15 13:00", tz="UTC")
    g1 = GS.record(tmp_path, c, t, now, before_bell=True)
    assert len(g1) == 3 and set(g1["feature_date"]) == {newest} and g1["before_bell"].all()
    t2 = t.copy()
    t2.loc[t2["y"].isna(), "x1"] = t2.loc[t2["y"].isna(), "x1"]      # same features
    g2 = GS.record(tmp_path, c, t2, now + pd.Timedelta(hours=1), before_bell=False)
    stored = pd.read_parquet(tmp_path / c["league"]["out_dir"] / c["league"]["guesses"]["file"])
    assert len(stored) == 6 and (stored["made_at"].nunique() == 2)             # the second run appended, the first rows were not touched
    assert (stored.iloc[:3]["p_boost"].to_numpy() == g1["p_boost"].to_numpy()).all()


def test_grade_fills_answers_and_counts_only_before_bell_guesses(tmp_path):
    c = _c()
    t = _table()
    now = _morning(t)
    GS.record(tmp_path, c, t, now, before_bell=True)
    GS.record(tmp_path, c, t, now + pd.Timedelta(hours=8), before_bell=False)       # a dry run
    r = GS.run(tmp_path, c, t, "grade")
    assert r["board"]["graded"] == 0 and r["board"]["pending"] == 3 and r["board"]["dry_run"] == 3
    newest = pd.to_datetime(t["date"]).max()
    t3 = t.copy()
    t3["date"] = pd.to_datetime(t3["date"])
    t3.loc[(t3["date"] == newest), "y"] = [2.0, 0.0, -2.0]                          # answers arrive
    r2 = GS.run(tmp_path, c, t3, "grade")
    assert r2["board"]["graded"] == 3 and r2["board"]["rows"] and "Graded before-bell guesses: 3" in r2["md"]
    stored = pd.read_parquet(tmp_path / c["league"]["out_dir"] / c["league"]["guesses"]["file"])
    assert stored["big"].notna().sum() == 6 and stored["graded_at"].astype(bool).sum() == 6
    one = GS.board(stored.iloc[:0], c)
    assert "no guesses" in one["verdict"]


def test_too_few_graded_guesses_gives_no_verdict(tmp_path):
    c = _c()
    c["league"]["guesses"]["min_graded"] = 300
    t = _table()
    GS.record(tmp_path, c, t, _morning(t), before_bell=True)
    t3 = t.copy()
    t3["date"] = pd.to_datetime(t3["date"])
    t3.loc[t3["date"] == t3["date"].max(), "y"] = 1.0
    r = GS.run(tmp_path, c, t3, "grade")
    assert "too few" in r["board"]["verdict"]


def test_before_bell_is_worked_out_from_the_clock_when_not_given(tmp_path):
    c = _c()
    t = _table()
    pre = GS.record(tmp_path, c, t, _morning(t))                                       # 08:00 ET on a weekday
    post = GS.record(tmp_path, c, t, _morning(t) + pd.Timedelta(hours=2))              # 10:00 ET, after the bell
    assert pre["before_bell"].all() and not post["before_bell"].any()


def test_guess_on_stale_features_is_stored_but_never_counted(tmp_path):
    c = _c()
    t = _table()
    newest = pd.to_datetime(t["date"]).max()
    late = pd.Timestamp(newest + pd.offsets.BDay(3)).tz_localize("UTC") + pd.Timedelta(hours=13)       # three sessions after the table's newest day
    g = GS.record(tmp_path, c, t, late, before_bell=True)
    assert g["stale"].all()
    fresh = GS.record(tmp_path, c, t, (pd.Timestamp(newest) + pd.offsets.BDay(1)).tz_localize("UTC") + pd.Timedelta(hours=13), before_bell=True)
    assert not fresh["stale"].any()
    t3 = t.copy()
    t3["date"] = pd.to_datetime(t3["date"])
    t3.loc[t3["date"] == newest, "y"] = [1.0, 2.0, 3.0]
    r = GS.run(tmp_path, c, t3, "grade")
    assert r["board"]["graded"] == 3 and r["board"]["stale"] == 3                           # only the fresh set counts
