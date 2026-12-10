"""Edge Method v2 chunk 1: universe filters, control pick, lean pilot fetch, correlation check (dial off)."""
import numpy as np
import pandas as pd
import pytest

from crowd_data import edge_v2
from crowd_data.config import load_config
from crowd_data.edge_v2 import lean, universe as U

from edge_v2_fixtures import cfg_on, chain, stock


def test_all_four_dials_ship_off():
    cfg = load_config()
    for part in edge_v2.PARTS:
        assert edge_v2.enabled(cfg, part) is False
    with pytest.raises(SystemExit):
        edge_v2.require(cfg, "universe")


def test_ai_core_is_watch_list_groups_only():
    cfg = load_config()
    core = U.ai_core(cfg)
    assert "NVDA" in core and "TSLA" in core and "APP" in core
    assert "SPY" not in core and "PLTR" not in core          # etf_base and context_ring are not the AI core
    assert len(core) == len(set(core))                         # INTC is in two layers, listed once


def test_filters_pass_and_fail_with_reasons():
    cfg = cfg_on("universe", universe__min_test_option_days=50, universe__test_start="2019-06-01",
                 universe__test_end="2021-12-31")
    s = stock(n=900)
    ok = U.check_name("OK", s, chain(s.iloc[::5], spread=0.1), cfg)
    assert ok["ok"], ok
    wide = U.check_name("WIDE", s, chain(s.iloc[::5], spread=1.5), cfg)   # 1.5 on a 4.0 straddle mid ~ 37%
    assert not wide["ok"] and "spread" in wide["reason"]
    short = U.check_name("NEW", s.iloc[:300], chain(s.iloc[:300:5]), cfg)
    assert not short["ok"] and "years" in short["reason"]
    none = U.check_name("NONE", s, pd.DataFrame(), cfg)
    assert not none["ok"] and "option" in none["reason"]


def test_control_pick_is_top_two_passing_by_2020_dollar_volume():
    cfg = cfg_on("universe")
    pool = U.control_pool(cfg)
    dv = {n: float(i) for sec in pool.values() for i, n in enumerate(sec)}   # last name in each list = biggest
    ranked = U.rank_control(dv, cfg)
    assert ranked["financials"][0] == "GS"
    checks = {n: {"ok": n != "GS"} for sec in pool.values() for n in sec}
    picked = U.pick_control(ranked, checks, cfg)
    assert picked["financials"] == ["C", "WFC"] and all(len(v) == 2 for v in picked.values())


def test_dollar_volume_by_year():
    s = stock(n=600)
    s["adj_close"], s["adj_volume"] = 10.0, 100.0
    assert U.dollar_volume(s, 2020) == 1000.0
    assert np.isnan(U.dollar_volume(s, 2030))


def test_lean_filter_keeps_near_30_45_expiries_and_band_and_held_contract():
    cfg = cfg_on("universe")
    s = stock(n=60, closes=np.linspace(100, 125, 60))        # +25%: the ATM strike from day 1 leaves +/-10% later
    c = chain(s, expiries_dte=(10, 34, 48, 90), strikes=(0.7, 1.3))
    out = lean.lean_filter(c, lean.raw_closes(s), cfg)
    assert list(out.columns) == cfg["edge_v2"]["fetch"]["columns"]
    dte = (out["expiry"] - out["date"]).dt.days
    assert dte.max() < 90 + 14                                  # the far 90-DTE expiries are dropped...
    assert dte.min() >= 0
    first = out[out["date"] == out["date"].min()]
    exp = first["expiry"].max()
    held = out[(out["expiry"] == exp) & (out["strike"] == 100.0)]
    quoted = c[(c["expiry"] == exp) & (c["strike"] == 100.0)]["date"]
    late = s[(s["close"] > 100 / 0.9) & s["date"].isin(quoted)]["date"]
    assert len(late) and late.isin(held["date"]).all()          # ...but the day-1 ATM contract keeps its quotes
    assert out["strike"].min() >= 100 * 0.9 - 1e-9 and out["strike"].max() <= 125 * 1.1 + 1e-9


def test_fetch_writes_only_the_lean_file_and_measures(tmp_path):
    cfg = cfg_on("universe")
    cfg["edge_v2"]["fetch"]["start"] = "2019-01-01"
    s = stock(n=300)
    c = chain(s.iloc[::3])
    raw = c.rename(columns={"expiry": "expiration", "type": "call_put", "iv": "vol"}).assign(act_symbol="ABC")
    raw["date"] = raw["date"].dt.date

    def reader(tickers, lo, hi):
        d = pd.to_datetime(raw["date"])
        return raw[(d >= pd.Timestamp(lo)) & (d <= pd.Timestamp(hi))]

    out = lean.fetch_ticker(reader, "ABC", lean.raw_closes(s), cfg, tmp_path, today=pd.Timestamp("2020-03-01").date(),
                            log=lambda *_: None)
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files == [lean.lean_path(tmp_path, cfg, "ABC")]      # no raw file left anywhere
    assert out["rows"] > 0 and out["bytes"] > 0
    back = lean.load_options(tmp_path, "ABC", cfg)
    assert len(back) == out["rows"]


def test_pilot_extrapolation_and_stop_plan():
    cfg = cfg_on("universe")
    pilot = [{"seconds": 60, "bytes": 5e6}, {"seconds": 120, "bytes": 15e6}, {"seconds": 90, "bytes": 10e6}]
    ext = lean.extrapolate(pilot, 30, cfg)
    assert ext["seconds_per_ticker"] == 90 and ext["mb_per_ticker"] == 10
    assert ext["total_minutes"] == 45 and ext["total_gb"] == 0.3 and ext["ok"]
    slow = lean.extrapolate([{"seconds": 300, "bytes": 1e6}], 30, cfg)     # 150 min: over the 60 min limit
    assert not slow["ok"] and slow["names_that_fit"] == 12
    ranked = U.rank_control({}, cfg)
    plan = lean.cut_down_plan(slow, ranked, cfg)
    assert plan[0].startswith("STOP") and "2 per sector" in plan[1]


def test_effective_n_and_correlation_check_by_hand():
    assert U.effective_n(10, 0.0) == 10
    assert U.effective_n(10, 0.5) == pytest.approx(10 / 5.5)
    rng = np.random.default_rng(3)
    f = pd.Series(rng.normal(0, 1, 300))
    wide = pd.DataFrame({f"N{i}": f + rng.normal(0, 0.5, 300) for i in range(5)})   # all driven by one factor
    res = U.correlation_check(wide, pd.DataFrame({"SMH": f}), f)
    assert res["rho_raw"] > 0.7 and abs(res["rho_after_factors"]) < 0.1
    assert res["effective_n_raw"] < 1.5 and res["effective_n_after_factors"] > 4.5
    assert all(v > 0.7 for v in res["r2_vs_smh"].values())
