"""Blind walk-forward: window starts earlier, no peeking still holds, slices flag thin periods, missing data is reported not filled."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd

from crowd_data import league_blind as LB
from crowd_data.config import load_config

BASE = load_config()


def _cfg(tmp_csv=None):
    c = copy.deepcopy(BASE)
    if tmp_csv is not None:                                       # these synthetic names stand in for the frozen list
        tmp_csv.write_text("ticker,layer,listed,status,source,retrieved,note\n" + "".join(f"{t},x,before,ok,s,2026-12-17,\n" for t in ("AAA", "BBB", "CCC")))
        c["league"]["universe_ai"]["file"] = str(tmp_csv)
    c["league"]["enabled"] = True
    c["league"]["blind"]["use_scored_arm"] = False                 # synthetic tables are not the frozen column lists
    c["league"]["min_train_rows"] = 60
    c["league"]["bootstrap"] = {"reps": 100, "seed": 1}
    c["league"]["engines"] = ["base_rate", "ridge", "boost", "counted"]
    c["league"]["size"]["engines"] = ["base_rate", "recent_vol", "iv_pct", "dumb_vol", "ridge", "boost", "counted"]
    return c


def _table(n_days=520, tickers=("AAA", "BBB", "CCC"), seed=5):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_days)
    rows = []
    for t in tickers:
        x = rng.normal(size=n_days)
        d = pd.DataFrame({"ticker": t, "date": dates, "y": 1.2 * x + rng.normal(size=n_days), "x1": x, "x2": rng.normal(size=n_days),
                          "recent_move_x": np.abs(rng.normal(size=n_days)), "iv_pct": rng.random(n_days), "iv_missing": 0.0,
                          "last_key": "None", "layer": "x", "era": "e", "talk_n": np.where(dates < "2025-06-01", np.nan, 1.0)})
        d.loc[d.index[-BASE["league"]["horizon"]:], "y"] = np.nan
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def test_blind_start_applies_and_nothing_else_changes():
    cfg = _cfg()
    b = LB.blind_cfg(cfg)
    assert b["league"]["start"] == cfg["league"]["blind"]["start"]
    assert b["league"]["engines"] == cfg["league"]["engines"] and b["league"]["horizon"] == cfg["league"]["horizon"]


def test_blind_run_scores_only_from_blind_start_and_flags_missing(tmp_path):
    cfg = _cfg(tmp_path / "u.csv")
    cfg["league"]["blind"]["start"] = "2025-01-02"
    cfg["league"]["blind"]["audit_columns"] = ["talk_n", "not_a_column"]
    cfg["league"]["blind"]["fit_heads"] = ["direction", "size", "trust"]
    t = _table()
    res = LB.run(t, cfg)
    assert pd.to_datetime(res["direction"]["preds"]["date"]).min() >= pd.Timestamp("2025-01-02")
    av = res["availability"]
    assert av["no_column"] == ["not_a_column"]
    assert av["missing_share"]["talk_n"]["2024"] == 1.0 and av["missing_share"]["talk_n"]["2025"] < 1.0
    assert "too few" in LB.report_md(res, LB.blind_cfg(cfg)) or "Missing-data audit" in res["md"]


def test_blind_no_peek_future_labels_change_nothing():
    cfg = LB.blind_cfg(_cfg())
    cfg["league"]["blind"]["start"] = "2025-01-02"
    cfg["league"]["start"] = "2025-01-02"
    t = _table()
    from crowd_data import league as LG
    p0 = LG.walk_forward(t, cfg)
    sessions = sorted(t["date"].unique())
    k = 400
    h = cfg["league"]["horizon"]
    t2 = t.copy()
    t2.loc[t2["date"] > pd.Timestamp(sessions[k - h]), "y"] *= -9.0
    p1 = LG.walk_forward(t2, cfg)
    a = p0[p0["date"] <= pd.Timestamp(sessions[k])].sort_values(["ticker", "date"]).reset_index(drop=True)
    b = p1[p1["date"] <= pd.Timestamp(sessions[k])].sort_values(["ticker", "date"]).reset_index(drop=True)
    for c in [c for c in a.columns if c.startswith("p_")]:
        np.testing.assert_allclose(a[c].to_numpy(), b[c].to_numpy(), err_msg=c)


def test_thin_slice_says_too_few():
    cfg = _cfg()
    cfg["league"]["blind"]["min_slice_rows"] = 10**9
    preds = pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=30), "y": np.arange(30) - 10.0, "p_base_rate": 0.5, "p_ridge": 0.6})
    rows = LB.slices(preds, cfg, "direction")
    assert all(r.get("note") == "too few, no verdict" for r in rows)


# ---- resume, speed, as-of (emci 2026-12-16 fix plan) ----
from crowd_data import league as LG  # noqa: E402
from crowd_data import paper_models as PM  # noqa: E402
from crowd_data import timeline_model as TMOD  # noqa: E402


def _small_cfg():
    cfg = _cfg()
    cfg["league"]["start"] = "2025-01-02"
    cfg["league"]["engines"] = ["base_rate", "ridge"]
    cfg["league"]["size"]["engines"] = ["base_rate", "ridge"]
    return cfg


def test_finished_sections_are_reused_on_restart_and_a_changed_config_starts_clean(tmp_path, monkeypatch):
    cfg, t = _small_cfg(), _table(n_days=420)
    key = LB.table_key(t, cfg)
    p0 = LG.walk_forward(t, cfg, LG.Ckpt(tmp_path, key))
    ck2 = LG.Ckpt(tmp_path, key)
    monkeypatch.setattr(PM, "fit_one", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a finished section was refit")))
    p1 = LG.walk_forward(t, cfg, ck2)
    pd.testing.assert_frame_equal(p0.reset_index(drop=True), p1.reset_index(drop=True))
    assert ck2.loaded > 0 and ck2.fitted == 0
    assert (tmp_path / "status.json").exists() and '"of"' in (tmp_path / "status.json").read_text()
    ck3 = LG.Ckpt(tmp_path, "another-key")
    assert not list(tmp_path.rglob("s*.parquet")) and ck3.loaded == 0


def test_a_half_written_section_is_refit_not_trusted(tmp_path):
    cfg, t = _small_cfg(), _table(n_days=420)
    key = LB.table_key(t, cfg)
    LG.walk_forward(t, cfg, LG.Ckpt(tmp_path, key))
    f = sorted((tmp_path / "direction").glob("s*.parquet"))[0]
    f.write_bytes(b"not a parquet file")
    ck = LG.Ckpt(tmp_path, key)
    p = LG.walk_forward(t, cfg, ck)
    assert len(p) > 0 and ck.fitted == 1


def test_hist_booster_fits_without_fingerprint_and_exact_booster_is_the_default():
    rng = np.random.default_rng(0)
    d = pd.DataFrame({"ticker": "A", "date": pd.bdate_range("2024-01-02", periods=300), "y": rng.normal(size=300), "x1": rng.normal(size=300)})
    spec = {"id": "b", "kind": "boosting", "n_estimators": 20, "max_depth": 2, "learning_rate": 0.1, "subsample": 0.8, "seed": 1}
    m = PM.fit_one({**spec, "impl": "hist"}, d, ["x1"], "y", fingerprint=False)
    assert m.train_hash == "walk-forward" and len(m.predict(d)) == 300
    assert type(PM.fit_one(spec, d, ["x1"], "y").est).__name__ == "GradientBoostingClassifier"
    cfg = _cfg()
    assert LG._specs(cfg)["boost"].get("impl") is None
    assert LG._specs(LB.blind_cfg(cfg))["boost"]["impl"] == "hist"


def test_asof_move_scale_never_reads_the_open_label_window_or_later():
    days = pd.DataFrame({"date": pd.bdate_range("2024-01-02", periods=200)})
    q = pd.Series(np.abs(np.random.default_rng(1).normal(size=200)), index=pd.DatetimeIndex(days["date"]))
    a = TMOD.asof_base(days, q, 5, 20)
    q2 = q.copy()
    q2.iloc[100:] *= 50.0
    b = TMOD.asof_base(days, q2, 5, 20)
    pd.testing.assert_series_equal(a.iloc[:105], b.iloc[:105])       # day 100 is first seen by the scale at session 105 (horizon 5)
    assert a.iloc[:24].isna().all() and a.iloc[30:].notna().all()    # too few earlier quiet days = missing, never filled


def test_pillar_weights_are_measured_only_from_before_the_month(tmp_path):
    from test_league_morning import _world
    cfg = _world(tmp_path)
    cfg["league"]["horizon"] = 5
    st = tmp_path / "store" / "stocks"
    idx = pd.read_parquet(st / "HUB.parquet")["date"]
    day0 = pd.Timestamp(idx.iloc[-3])
    lg = tmp_path / cfg["league"]["out_dir"]
    lg.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"ticker": "HUB", "day0": day0, "sign": 1.0, "trust": 1.0}]).to_parquet(lg / "anchor_tags.parquet")
    names = [p.stem for p in st.glob("*.parquet") if p.stem not in ("SPY", "SMH", "HUB")]
    tab = pd.DataFrame([{"ticker": t, "date": d, "y": 0.0, "prop_dose": 9.0, "prop_binary": 9.0} for t in names for d in pd.to_datetime(idx.iloc[-6:])])
    t1, info = LB.asof_prop(tmp_path, cfg, tab)
    assert info["months"] == 1 and (t1["prop_dose"] != 9.0).all()           # the all-years numbers are replaced
    cut = pd.Timestamp(day0.year, day0.month, 1)
    for f in st.glob("*.parquet"):                                           # poison every price from the month's start on
        d = pd.read_parquet(f)
        m = pd.to_datetime(d["date"]) >= cut
        d.loc[m, ["open", "high", "low", "close"]] = d.loc[m, ["open", "high", "low", "close"]] * np.random.default_rng(5).uniform(0.5, 2.0, (int(m.sum()), 4))
        d.to_parquet(f)
    t2, _ = LB.asof_prop(tmp_path, cfg, tab)
    pd.testing.assert_frame_equal(t1.sort_values(["ticker", "date"]).reset_index(drop=True), t2.sort_values(["ticker", "date"]).reset_index(drop=True))


def test_audit_reads_missing_and_have_flags_not_nan():
    cfg = _cfg()
    cfg["league"]["blind"]["audit_columns"] = ["talk_missing", "fil_have"]
    t = pd.DataFrame({"date": pd.to_datetime(["2025-01-02", "2025-01-03", "2026-01-02", "2026-01-05"]), "talk_missing": [1.0, 1.0, 0.0, 1.0], "fil_have": [0.0, 1.0, 1.0, 1.0]})
    av = LB.availability(t, cfg)["missing_share"]
    assert av["talk_missing"] == {"2025": 1.0, "2026": 0.5} and av["fil_have"] == {"2025": 0.5, "2026": 0.0}


def test_coverage_gate_fails_when_the_source_has_data_but_the_table_is_empty_and_lists_dropped_inputs():
    from crowd_data import league_coverage as CV
    cfg = _cfg()
    t = pd.DataFrame({"date": pd.to_datetime(["2025-06-02", "2025-06-03", "2026-06-01", "2026-06-02"]), "talk_missing": [1.0, 1.0, 1.0, 1.0], "reco_missing": [1.0, 1.0, 0.0, 0.0],
                      "pcr_missing": 1.0, "iv_missing": 0.0, "surprise_missing": 0.0, "cone_missing": 1.0})
    src = {"news": {2026: 500}, "reco": {2025: 40, 2026: 40}, "options_volume": {2025: 0.0, 2026: None}}
    r = CV.check(t, src, cfg)
    assert not r["pass"] and ("headline", 2026) in r["failed"] and ("analyst", 2025) in r["failed"]
    assert ("headline", 2025) not in r["failed"]                       # no headline source in 2025: not a failure, never imputed
    assert r["dropped"] == ["putcall"]
    t2 = t.assign(talk_missing=[1.0, 1.0, 0.0, 0.0], reco_missing=[0.0, 0.0, 0.0, 0.0])
    assert CV.check(t2, src, cfg)["pass"]


def test_unknown_stays_unknown_not_zero_for_the_histogram_booster():
    import numpy as np
    from crowd_data import league_blind as LB, paper_models as PM
    t = pd.DataFrame({"iv_pct": [0.9, 0.0, 0.3], "iv_missing": [0.0, 1.0, 0.0], "semis_up": [1.0, 0.5, 0.0], "rel20": [3.0, 0.0, -2.0],
                      "pcr": [0.1, 0.0, 0.0], "pcr_missing": [0.0, 1.0, 1.0]})
    m = LB.mask_missing(t)
    assert m["iv_pct"].isna().tolist() == [False, True, False] and m["iv_pct"].iloc[0] == 0.9      # real value kept, a real 0.0 is not confused with unknown
    assert m["pcr"].isna().tolist() == [False, True, True]
    assert m["semis_up"].isna().tolist() == [False, True, False] and m["rel20"].isna().tolist() == [False, True, False]
    assert t["iv_pct"].iloc[1] == 0.0                                                              # the input table is not changed
    spec = {"id": "h", "kind": "boosting", "impl": "hist", "n_estimators": 20, "max_depth": 2, "learning_rate": 0.2, "seed": 1}
    rng = np.random.default_rng(0)
    tr = pd.DataFrame({"a": rng.normal(size=200), "b": rng.normal(size=200)})
    tr["y"] = (tr["a"] + rng.normal(size=200) * 0.5)
    tr.loc[::7, "b"] = np.nan
    assert PM.nan_aware(spec) and not PM.nan_aware({**spec, "impl": "exact"})
    mdl = PM.fit_one(spec, tr, ["a", "b"], "y", fingerprint=False)
    assert np.isfinite(mdl.predict(tr)).all()
    assert np.isnan(mdl._x(tr)).any()                  # NaN reaches the booster; the exact one would have had 0 here
    ex = PM.fit_one({**spec, "impl": "exact", "subsample": 1.0}, tr, ["a", "b"], "y", fingerprint=False)
    assert not np.isnan(ex._x(tr)).any()
    tr["c"] = np.nan                                    # a column with no value at all (CI's booster crashed on this): held constant, no crash
    m3 = PM.fit_one(spec, tr, ["a", "b", "c"], "y", fingerprint=False)
    assert np.isfinite(m3.predict(tr)).all() and (m3._x(tr)[:, 2] == 0).all()


def test_frozen_ai_universe_is_clean_and_thin_names_are_reported_not_hidden():
    cfg = load_config()
    f = LB.frozen_universe(cfg)
    U = cfg["league"]["universe_ai"]
    names = set(f["ticker"])
    assert len(f) == len(names) and 35 <= len(names) <= 45
    assert set(U["must_have"]) <= names                              # TSM, ASML, ARM
    assert not names & set(U["benchmarks"]) and not names & set(U["cut_examples"])
    assert "CBRS" not in names                                      # pending the live exchange check
    assert set(f["status"]) <= {"ok", "thin"} and (f["source"] != "").all() and (f["retrieved"] != "").all()
    dates = pd.bdate_range("2022-11-30", "2026-12-14")
    rows = [{"ticker": t, "date": d} for t in ("NVDA", "TSM") for d in dates] + [{"ticker": "ANT", "date": d} for d in dates[-20:]]
    tab = pd.DataFrame(rows)
    keep, rep = LB.restrict_universe(tab, cfg, "2025-01-02")
    assert set(keep["ticker"]) == {"NVDA", "TSM"} and rep["thin_excluded"][:1] == ["ANT"] and "ANT" not in rep["missing_from_table"]


def test_page_universe_always_shows_the_frozen_list():
    from crowd_data import universe as UNI
    cfg = load_config()
    assert set(LB.frozen_universe(cfg)["ticker"]) <= UNI.shown(cfg)        # ARM and ASML were cut by the old core list, so they never reached the table


def test_parked_heads_are_not_fitted_and_size_is_identical(tmp_path):
    cfg = _cfg(tmp_path / "u.csv")
    cfg["league"]["blind"]["start"] = "2025-01-02"
    t = _table()
    c_all = copy.deepcopy(cfg); c_all["league"]["blind"]["fit_heads"] = ["direction", "size", "trust"]
    c_one = copy.deepcopy(cfg); c_one["league"]["blind"]["fit_heads"] = ["size"]
    a, b = LB.run(t, c_all), LB.run(t, c_one)
    assert b["direction"]["n_rows"] == 0 and b["trust"]["n_rows"] == 0 and a["direction"]["n_rows"] > 0
    pa = a["size"]["preds"].sort_values(["ticker", "date"]).reset_index(drop=True)
    pb = b["size"]["preds"].sort_values(["ticker", "date"]).reset_index(drop=True)
    for c in [c for c in pa.columns if c.startswith("p_")]:
        np.testing.assert_allclose(pa[c].to_numpy(), pb[c].to_numpy(), err_msg=c)
