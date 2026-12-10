"""Edge-reset chunk E: timing chooser (dial timing_chooser, default off). Paper backtest only."""
import copy

import numpy as np
import pandas as pd

from crowd_data import timing
from crowd_data.config import load_config

from fixtures import all_strategies_cfg  # noqa: E402

CFG = all_strategies_cfg()


def on():
    c = copy.deepcopy(CFG)
    c["timing_chooser"]["enabled"] = True
    return c


def test_dial_ships_off():
    assert timing.enabled(load_config()) is False


def _inputs():
    cfg = on()
    T = cfg["timing_chooser"]
    d = pd.to_datetime(["2022-01-03", "2022-01-04", "2022-01-05", "2022-01-06"])
    gap = [T["cheap_min_gap"] + 0.1, T["cheap_min_gap"] + 0.1, T["rich_max_gap"] - 0.1,
           (T["cheap_min_gap"] + T["rich_max_gap"]) / 2]
    pred = pd.DataFrame({"ticker": "AAA", "date": d, "h": 10, "pred_gap": gap, "straddle_ret": [5.0, 7.0, -3.0, 1.0]})
    labels = pd.DataFrame({"ticker": ["AAA", "AAA"], "signal_date": [d[0], d[0]], "strategy": ["s1", "s1"],
                           "bucket": [T["signal_bucket"], "other"], "direction": ["C", "C"], "return_pct": [40.0, -99.0]})
    spreads = pd.DataFrame({"ticker": ["AAA"], "entry_date": [d[2]], "structure": [T["rich_structure"]],
                            "outcome": ["target"], "return_on_risk_pct": [12.0]})
    return cfg, pred, labels, spreads


def test_gauge_picks_the_play_per_day():
    cfg, pred, labels, spreads = _inputs()
    c = timing.choose(pred, labels, spreads, cfg)
    assert c["action"].tolist() == ["call_put", "straddle", "sell_spread", "sit_out"]
    r = c["return_pct"].tolist()
    assert r[0] == 40.0 and r[1] == 7.0 and r[2] == 12.0 and np.isnan(r[3])   # signal / straddle / spread / none


def test_missing_inputs_never_invent_a_return():
    cfg, pred, _, _ = _inputs()
    c = timing.choose(pred, None, None, cfg)
    assert "call_put" not in set(c["action"])                    # no signals: cheap days become straddles
    assert c.loc[c["action"] == "sell_spread", "return_pct"].isna().all()
    assert timing.backtest(timing.choose(pd.DataFrame(), None, None, cfg), cfg)["rows"] == []


def test_backtest_compares_with_every_day_and_uses_the_bar():
    cfg = on()
    rng = np.random.default_rng(3)
    n = 1500
    d = pd.bdate_range("2021-01-04", periods=n)
    gap = rng.normal(0, 0.1, n)
    pred = pd.DataFrame({"ticker": "AAA", "date": d, "h": 10, "pred_gap": gap,
                         "straddle_ret": 300 * gap + rng.normal(-5, 10, n)})   # planted: cheap straddles pay
    bt = timing.backtest(timing.choose(pred, None, None, cfg), cfg)
    st = next(r for r in bt["rows"] if r["action"] == "straddle")
    assert st["beats_every_day"] and st["chooser"]["avg_pct"] > 0
    assert bt["bar"] >= cfg["data_check"]["preregistered"]["min_t"]
    assert ("straddle" in bt["cleared"]) == (st["clears_bar"] and st["beats_every_day"])
    b = timing.block(bt)
    assert b["paper_only"] and {a["action"] for a in b["actions"]} >= {"straddle", "chooser"}
    md = timing.to_markdown(bt, cfg)
    assert "straddle" in md and "every day" in md
