"""Paper desk C7: the one retest (date-guarded, once-only, config bars), the daily run end to end, ATM IV."""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from crowd_data import paper_day as PD
from crowd_data import paper_models as PM
from crowd_data import paper_retest as RT
from crowd_data import paper_trader as PT
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

CFG = load_config()
R = CFG["paper_desk"]["retest"]
M = PM.settings(CFG)


def _table(signal=True, seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", "2026-11-30")
    n = len(dates)
    x = rng.normal(size=n)
    y = (x * 1.5 if signal else 0.0) + rng.normal(size=n)
    one = pd.DataFrame({"ticker": "NVDA", "date": dates, "y": y, "good_p": x, "bad_p": rng.normal(size=n)})
    two = one.assign(ticker="AMD", y=one["good_p"] * (1.5 if signal else 0.0) + rng.normal(size=n))   # a second name: the holdout needs min_rows
    return pd.concat([one, two], ignore_index=True)


def test_retest_refuses_before_its_date_and_runs_only_once(tmp_path):
    t = _table()
    PM.fit_seed(t, CFG, tmp_path / "m")
    early = pd.Timestamp(R["not_before"]) - pd.Timedelta(days=1)
    with pytest.raises(ValueError):
        RT.run_retest(t, CFG, tmp_path / "m", tmp_path, early)
    res = RT.run_retest(t, CFG, tmp_path / "m", tmp_path, pd.Timestamp(R["not_before"]))
    assert res["models"]["seed_ridge"]["verdict"] == "PASS" and res["verdict"] == "PASS"
    assert res["models"]["shadow_counted"]["verdict"] == "FAIL"        # the base rate cannot beat itself
    with pytest.raises(FileExistsError):
        RT.run_retest(t, CFG, tmp_path / "m", tmp_path, pd.Timestamp(R["not_before"]))


def test_retest_fails_and_parks_when_there_is_no_signal(tmp_path):
    t = _table(signal=False)
    PM.fit_seed(t, CFG, tmp_path / "m")
    res = RT.run_retest(t, CFG, tmp_path / "m", tmp_path, pd.Timestamp(R["not_before"]))
    assert res["verdict"].startswith("FAIL")


def test_brier_skill_is_zero_for_the_base_rate_and_positive_for_a_better_model():
    y = np.array([1, 0, 1, 1, 0, 0, 1, 0])
    assert abs(RT.brier_skill(np.full(8, y.mean()), y)) < 1e-12
    assert RT.brier_skill(np.where(y == 1, 0.8, 0.2), y) > 0


def _chain(spot=100.0):
    return pd.DataFrame([
        dict(expiry="2027-01-15", type="C", strike=100.0, bid=4.0, ask=4.2, iv=0.40, open_interest=100.0, volume=5.0),
        dict(expiry="2027-01-15", type="P", strike=100.0, bid=3.8, ask=4.0, iv=0.50, open_interest=100.0, volume=5.0),
        dict(expiry="2026-12-18", type="C", strike=100.0, bid=1.0, ask=1.1, iv=9.0, open_interest=100.0, volume=5.0)])


def test_atm_iv_uses_the_covering_expiry_only(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    now = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
    sid = L.add_snapshot(ticker="NVDA", taken_at=now, source="y", spot=100.0, n_raw=3, n_kept=3, drops={})
    L.add_quotes(sid, _chain())
    assert abs(PD.atm_iv(L, "NVDA", "2026-12-14", PT.T(CFG)) - 0.45) < 1e-9
    assert PD.atm_iv(L, "AMD", "2026-12-14", PT.T(CFG)) is None


def test_daily_run_end_to_end_snapshot_trade_and_no_cells_means_no_trade(tmp_path, monkeypatch):
    from crowd_data import chain_snapshot as CS
    monkeypatch.setattr(CS, "snapshot_tickers", lambda cfg: ["NVDA"])
    L = Ledger(tmp_path / "l.sqlite")
    PM.fit_seed(_table(), CFG, tmp_path / "m", ledger=L)
    models = {s["id"]: PM.load_seed(tmp_path / "m", s["id"]) for s in M["specs"]}
    now = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
    cells = pd.DataFrame([dict(ticker="NVDA", date=pd.Timestamp("2026-12-11"), good_p=4.0, bad_p=0.0, cone_p50_d5=60.0)])
    res = PD.run_day(L, CFG, cells, models, lambda t: (100.0, _chain()), now, sleep=lambda s: None)
    assert res["snapshot"]["ok"] == ["NVDA"] and L.count("chain_snapshots") == 1
    live = M["live_seat"]
    assert res["cards"][live][0]["call"] == "CALL"            # strong dose, big counted move vs ~45% IV implied move
    # same day, no cells at all: nothing trades, nothing breaks
    L2 = Ledger(tmp_path / "l2.sqlite")
    PM.fit_seed(_table(), CFG, tmp_path / "m2", ledger=L2)
    r2 = PD.run_day(L2, CFG, pd.DataFrame(columns=["ticker"]), {s["id"]: PM.load_seed(tmp_path / "m2", s["id"]) for s in M["specs"]}, lambda t: (100.0, _chain()), now, sleep=lambda s: None)
    assert L2.count("paper_trades") == 0 and all(c == [] for c in r2["cards"].values())


def test_export_writes_the_whole_table_and_only_todays_unlabelled_rows(tmp_path):
    from crowd_data import paper_export as PEX
    t = _table().assign(last_key=None, layer="L1")
    last = t["date"].max()
    t.loc[t["date"] >= last - pd.Timedelta(days=6), "y"] = np.nan          # the newest sessions have no 5-day outcome yet
    out = PEX.export(t, CFG, tmp_path)
    assert out["table"] == len(t)
    today = pd.read_parquet(tmp_path / CFG["paper_desk"]["day"]["cells_file"])
    assert set(today["ticker"]) == {"NVDA", "AMD"} and (today["date"] == last).all() and today["y"].isna().all()
    back = pd.read_parquet(tmp_path / CFG["paper_desk"]["day"]["table_file"])
    PM.fit_seed(back, CFG, tmp_path / "m")                                  # the exported table is what the seed trains from


def test_stale_cells_never_drive_a_trade(tmp_path, monkeypatch):
    from crowd_data import chain_snapshot as CS
    monkeypatch.setattr(CS, "snapshot_tickers", lambda cfg: ["NVDA"])
    L = Ledger(tmp_path / "l.sqlite")
    PM.fit_seed(_table(), CFG, tmp_path / "m", ledger=L)
    models = {s["id"]: PM.load_seed(tmp_path / "m", s["id"]) for s in M["specs"]}
    now = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
    old = pd.DataFrame([dict(ticker="NVDA", date=pd.Timestamp("2026-11-20"), good_p=4.0, bad_p=0.0, cone_p50_d5=60.0)])
    res = PD.run_day(L, CFG, old, models, lambda t: (100.0, _chain()), now, sleep=lambda s: None)
    assert res["stale_cells"] is True and L.count("paper_trades") == 0
    assert PD.cells_stale(pd.DataFrame(columns=["ticker"]), now, CFG)


def test_a_lagging_name_is_left_out_while_fresh_names_still_trade():
    cells = pd.DataFrame([dict(ticker="NVDA", date=pd.Timestamp("2026-12-11")), dict(ticker="AMD", date=pd.Timestamp("2026-11-01"))])
    assert list(PD.fresh_rows(cells, "2026-12-14", CFG)["ticker"]) == ["NVDA"]
