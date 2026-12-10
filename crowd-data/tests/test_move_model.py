"""Split brain (dial move_model, default off): stock-move rows, the move model, pricing math, walk-forward judge."""
import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import move_model as mm
from crowd_data.config import load_config
from crowd_data.train_baseline import log_trial

from fixtures import all_strategies_cfg  # noqa: E402
from test_training import options_for, synthetic_stock

CFG = all_strategies_cfg()


def on():
    c = copy.deepcopy(CFG)
    c["move_model"]["enabled"] = True
    c["move_model"]["min_train_rows"] = 50
    return c


def test_dial_ships_off():
    assert load_config()["move_model"]["enabled"] is False


def test_rows_measure_the_move_in_implied_units_and_never_look_ahead():
    s = synthetic_stock(n=200)
    rows = mm.ticker_rows("SPY", s, options_for(s), on())
    h = CFG["move_model"]["horizons"][0]
    r = rows.iloc[10]
    i = s.index[s["date"] == r["date"]][0]
    want = np.log(s["adj_close"].iloc[i + h] / s["adj_close"].iloc[i]) / (r["iv_atm"] * np.sqrt(h / 252))
    assert r[f"z_{h}"] == pytest.approx(want)
    assert r[f"end_{h}"] == s["date"].iloc[i + h]
    assert rows[f"z_{h}"].iloc[-h:].isna().all()                     # future not there yet: unknown, not 0
    cut = s["date"].iloc[120]
    b = s.copy()
    b.loc[b["date"] > cut, ["adj_close", "close", "adj_high"]] *= 3
    rb = mm.ticker_rows("SPY", b, options_for(s), on())
    feats = [c for c in mm.MOVE_FEATURES if c in rows]
    pd.testing.assert_frame_equal(rows.loc[rows["date"] <= cut, feats].reset_index(drop=True),
                                  rb.loc[rb["date"] <= cut, feats].reset_index(drop=True))


def test_black_scholes_known_values_and_expiry_payoff():
    assert mm.bs_price(100, 100, 1.0, 0.2, "C") == pytest.approx(7.9656, abs=1e-3)   # textbook ATM, r=0
    assert mm.bs_price(100, 100, 1.0, 0.2, "P") == pytest.approx(7.9656, abs=1e-3)   # put-call parity at r=0
    assert mm.bs_price(110, 100, 0.0, 0.2, "C") == pytest.approx(10.0)
    assert mm.bs_price(110, 100, 0.0, 0.2, "P") == pytest.approx(0.0)


def test_option_odds_follow_the_move():
    cfg = on()
    cost = float(mm.bs_price(100, 100, 40 / 365, 0.3, "C"))
    up = mm.option_odds(np.full(1000, 2.0), 100, 100, 40, 0.3, "C", cost, 10, cfg)
    down = mm.option_odds(np.full(1000, -2.0), 100, 100, 40, 0.3, "C", cost, 10, cfg)
    assert up[0] == 1.0 and down[0] == 0.0 and up[1] >= up[0] * 0 and down[1] == 0.0
    assert mm.horizon_for(40, cfg) in cfg["move_model"]["horizons"]


def test_model_learns_a_real_pattern_and_reports_walk_forward():
    cfg = on()
    rng = np.random.default_rng(4)
    n = 3000
    dates = pd.to_datetime(rng.choice(pd.bdate_range("2019-01-02", "2025-06-01"), n))
    rows = pd.DataFrame({"ticker": rng.choice(["AAA", "BBB"], n), "date": dates})
    for f in mm.MOVE_FEATURES:
        rows[f] = rng.normal(size=n)
    for h in cfg["move_model"]["horizons"]:
        rows[f"z_{h}"] = 0.8 * rows["ret_5"] + rng.normal(0, 1, n)     # ret_5 really predicts the move
        rows[f"end_{h}"] = dates + pd.Timedelta(days=h * 2)
    model = mm.MoveModel(cfg).fit(rows.iloc[:2000], rows[f"z_{cfg['move_model']['horizons'][0]}"].iloc[:2000])
    mu = model.draws(rows.iloc[2000:]).mean(axis=1)
    assert np.corrcoef(mu, rows["z_5"].iloc[2000:])[0, 1] > 0.3

    m = 600
    ld = pd.to_datetime(rng.choice(pd.bdate_range("2019-03-01", "2025-06-01"), m))
    labels = pd.DataFrame({"ticker": rng.choice(["AAA", "BBB"], m), "strategy": "s", "bucket": "dte_30_45",
                           "direction": rng.choice(["C", "P"], m), "signal_date": ld, "entry_date": ld,
                           "expiry": ld + pd.Timedelta(days=40), "strike": 100.0, "entry_cost": 4.0,
                           "exit_date": ld + pd.Timedelta(days=15), "return_pct": rng.normal(0, 50, m),
                           "outcome": rng.choice(["target", "stop", "timeout"], m), "iv_atm": 0.3})
    for f in mm.MOVE_FEATURES:
        if f != "iv_atm":
            labels[f] = rng.normal(size=m)
    tiers = pd.DataFrame({"ticker": ["AAA", "BBB"], "tier": ["FULL", "FULL"]})
    close = pd.Series(100.0, index=pd.bdate_range("2019-01-01", "2025-12-31"))
    res = mm.run(rows, labels, tiers, {"AAA": close, "BBB": close}, cfg)
    assert res["folds"] and res["horizons"]
    eng = res["buckets"]["dte_30_45"]
    assert {"counted (profit)", "split brain (profit)", "split brain (double, at check-in)"} <= set(eng)
    assert "Report only" in mm.to_markdown(res, cfg)


def test_settings_id_counts_local_dials(tmp_path):
    res = pd.DataFrame({"set": ["test_FULL"], "expectancy_pct": [1.0]})
    a = log_trial(res, CFG, 1, tmp_path / "log.csv")
    flipped = copy.deepcopy(CFG)
    flipped["features"]["vol_set"]["enabled"] = not flipped["features"]["vol_set"]["enabled"]
    assert log_trial(res, flipped, 1, tmp_path / "log.csv") != a
    pushed = copy.deepcopy(CFG)
    pushed["signals"]["push"]["site"] = "https://example.invalid"
    assert log_trial(res, pushed, 1, tmp_path / "log.csv") == a              # push target never changes the id


def test_progress_lines_count_up_and_estimate_time_left():
    from crowd_data.progress import Progress
    lines, t = [], [0.0]
    p = Progress(4, "labels", lines.append, clock=lambda: t[0])
    p.starting("first")
    t[0] = 30.0
    p.done_one("NVDA: 12 labelled signals")
    assert "[labels 0/4   0%" in lines[0] and "working it out" in lines[0]
    assert "2/4  50%" in lines[1] and "~30s left" in lines[1] and "NVDA" in lines[1]
    p.finish()
    assert lines[-1] == "[labels done in 30s]" and all(l.isascii() for l in lines)
