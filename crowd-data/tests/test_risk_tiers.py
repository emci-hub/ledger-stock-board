import copy

import pandas as pd

from crowd_data.config import load_config
from crowd_data.core import engine, risk_tiers
from crowd_data import scoreboard

from test_core import _test_strategies, build_store, history, make_cfg  # noqa: F401 (fixture)
from test_model_suite import TIERS
from test_model_suite import synth_labels as _synth


def synth_labels():
    return _synth().assign(max_multiple_if_held=1.5)

CFG = load_config()


def on(cfg):
    c = copy.deepcopy(cfg)
    c["signals"]["tiers"]["enabled"] = True
    return c


def o(double, ev, enough=True):
    return {"enough": enough, "double": double, "expected_profit_pct": ev}


def fixed(cfg):
    c = on(cfg)
    c["signals"]["tiers"]["split"] = "fixed"
    return c


def test_fixed_mode_uses_config_levels_first_match():
    cfg = fixed(CFG)
    levels = {lv["name"]: lv for lv in cfg["signals"]["tiers"]["levels"]}
    for name in ("Low", "Medium", "High"):
        assert risk_tiers.tier_for(o(levels[name]["min_double_chance"], 1.0), cfg) == name
    assert risk_tiers.tier_for(o(levels["Low"]["min_double_chance"], 50, enough=False), cfg) is None   # thin history


def test_quantile_mode_splits_by_past_setups_and_fills_every_tier():
    cfg = on(CFG)
    cfg["signals"]["tiers"]["split"] = "quantile"
    rows = []
    for i, rate in enumerate([0.10, 0.20, 0.30, 0.40, 0.50, 0.60]):           # six past setups, rising double chance
        n = cfg["signals"]["odds"]["min_cases"]
        k = int(round(rate * n))
        rows += [{"strategy": f"s{i}", "bucket": "dte_30_45", "direction": "C",
                  "outcome": "target" if j < k else "stop"} for j in range(n)]
    cuts = risk_tiers.cutoffs(pd.DataFrame(rows), cfg)
    assert cuts and cuts[0] < cuts[1]
    got = [risk_tiers.tier_for(o(d, -5.0), cfg, cuts) for d in (10, 35, 60)]   # negative EV still counts (paper)
    assert got == list(cfg["signals"]["tiers"]["quantile_names"])
    cfg["signals"]["tiers"]["min_expected_profit_pct"] = 0.0
    assert risk_tiers.tier_for(o(60, -5.0), cfg, cuts) is None                  # optional floor
    assert risk_tiers.tier_for(o(60, 1.0), cfg, None) is None                   # no cut points: no tier


def test_dial_off_leaves_tickets_alone(tmp_path):
    days, _, _ = build_store(tmp_path)
    cfg = make_cfg()
    cfg["signals"]["tiers"]["enabled"] = False
    doc = engine.run_day(cfg, tmp_path, days[100], history(), log=lambda *_: None)
    assert all("risk_tier" not in t for t in doc["tickets"]) and doc["risk_tiers"] is None


def test_dial_on_tags_every_ticket_not_just_the_pick(tmp_path):
    days, _, _ = build_store(tmp_path)
    cfg = on(make_cfg())
    doc = engine.run_day(cfg, tmp_path, days[100], history(), log=lambda *_: None)
    ts = [t for t in doc["tickets"] if t["call"] in ("CALL", "PUT")]
    assert doc["risk_tiers"] == risk_tiers.names(cfg)
    cuts = doc["risk_tier_cuts"]
    assert len(ts) > 1 and all(t["risk_tier"] == risk_tiers.tier_for(t["odds"], cfg, cuts) for t in ts)
    assert sum(t["judge"]["picked"] for t in ts) == 1          # headline pick unchanged
    assert all(t["paper_only"] is True for t in ts)


def test_backtest_uses_training_odds_and_luck_bar():
    cfg = on(CFG)
    bt = risk_tiers.backtest(synth_labels(), TIERS, cfg)
    assert bt["levels"] == risk_tiers.names(cfg)
    assert bt["luck"]["rows"] >= 1 and bt["luck"]["t_bar"] > 1.96
    more = risk_tiers.backtest(synth_labels(), TIERS, cfg, prior_rows=13)          # baseline rows count too
    assert more["luck"]["rows"] == bt["luck"]["tier_rows"] + 13 and more["luck"]["t_bar"] > bt["luck"]["t_bar"]
    for tiers in bt["buckets"].values():
        for m in tiers.values():
            assert m["verdict"] in ("still learning", "not paying", "passes luck check", "positive, could be luck")
    md = risk_tiers.to_markdown(bt, cfg)
    assert "Luck bar" in md and "paper only" in md


def test_scoreboard_carries_tiers_only_when_given():
    cfg = on(CFG)
    labels = synth_labels()
    specs = {"expiry_7_14": "dte_7_14"}
    off = scoreboard.build(labels, TIERS, cfg, "k", specs)
    assert off["specialists"][0]["risk_tiers"] is None and off["risk_tier_luck"] is None
    bt = risk_tiers.backtest(labels, TIERS, cfg)
    b = scoreboard.build(labels, TIERS, cfg, "k", specs, None, bt)
    rows = b["specialists"][0]["risk_tiers"]
    assert [r["tier"] for r in rows] == bt["levels"] and b["risk_tier_luck"] == bt["luck"]


def test_yolo_bets_every_signal_and_shows_its_risk():
    cfg = on(CFG)
    bt = risk_tiers.backtest(synth_labels(), TIERS, cfg)
    y = risk_tiers.yolo_name(cfg)
    assert y and bt["levels"][-1] == y
    for b, tiers in bt["buckets"].items():
        assert tiers[y]["n"] >= max(m["n"] for m in tiers.values())            # YOLO = all signals in the bucket
        assert tiers[y]["worst_losing_streak"] >= 1 and tiers[y]["max_drawdown_pct"] <= 0
    assert "control group" in risk_tiers.to_markdown(bt, cfg)
    off = copy.deepcopy(cfg)
    off["signals"]["tiers"]["yolo"] = False
    assert risk_tiers.yolo_name(off) is None and y not in risk_tiers.names(off)


def test_risk_numbers():
    r = risk_tiers.risk(pd.Series([50.0, -100.0, -100.0, 30.0, -10.0]))
    assert r["worst_losing_streak"] == 2 and r["max_drawdown_pct"] == -200.0 and r["lose_all_pct"] == 40.0


def test_yolo_flag_on_every_live_bet(tmp_path):
    days, _, _ = build_store(tmp_path)
    doc = engine.run_day(on(make_cfg()), tmp_path, days[100], history(), log=lambda *_: None)
    assert all(t["yolo"] is (t["call"] in ("CALL", "PUT")) for t in doc["tickets"])
