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


def test_tier_comes_from_config_levels_first_match():
    cfg = on(CFG)
    levels = {lv["name"]: lv for lv in cfg["signals"]["tiers"]["levels"]}
    low, med, high = levels["Low"], levels["Medium"], levels["High"]
    assert risk_tiers.tier_for(o(low["min_double_chance"], low["min_expected_profit_pct"] + 1), cfg) == "Low"
    assert risk_tiers.tier_for(o(med["min_double_chance"], med["min_expected_profit_pct"] + 1), cfg) == "Medium"
    assert risk_tiers.tier_for(o(high["min_double_chance"], high["min_expected_profit_pct"] + 1), cfg) == "High"
    # a long shot without enough expected profit gets no tier; thin history never gets one
    assert risk_tiers.tier_for(o(high["min_double_chance"], high["min_expected_profit_pct"]), cfg) is None
    assert risk_tiers.tier_for(o(low["min_double_chance"], 50, enough=False), cfg) is None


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
    assert doc["risk_tiers"] == [lv["name"] for lv in cfg["signals"]["tiers"]["levels"]]
    assert len(ts) > 1 and all(t["risk_tier"] == risk_tiers.tier_for(t["odds"], cfg) for t in ts)
    assert sum(t["judge"]["picked"] for t in ts) == 1          # headline pick unchanged
    assert all(t["paper_only"] is True for t in ts)


def test_backtest_uses_training_odds_and_luck_bar():
    cfg = on(CFG)
    bt = risk_tiers.backtest(synth_labels(), TIERS, cfg)
    assert bt["levels"] == [lv["name"] for lv in cfg["signals"]["tiers"]["levels"]]
    assert bt["luck"]["rows"] >= 1 and bt["luck"]["t_bar"] > 1.96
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
