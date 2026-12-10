"""Edge-reset chunk A: freeze the setup list and the pre-registered bar. Both dials ship off."""
import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import coach, data_check
from crowd_data.config import load_config
from crowd_data.strategies import check_freeze, freeze_violations, tried_setups

from fixtures import all_strategies_cfg  # noqa: E402
from test_training import labelled

CFG = all_strategies_cfg()
TIERS = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})


def test_dials_ship_off():
    cfg = load_config()
    assert cfg["strategies"]["freeze"]["enabled"] is False
    assert cfg["data_check"]["preregistered"]["enabled"] is False
    assert freeze_violations(cfg) == []


def test_freeze_stops_an_unlisted_setup():
    cfg = copy.deepcopy(CFG)
    cfg["strategies"]["freeze"] = {"enabled": True, "list": list(cfg["strategies"]["enabled"][1:])}
    extra = cfg["strategies"]["enabled"][0]
    assert freeze_violations(cfg) == [extra]
    with pytest.raises(SystemExit, match=extra):
        check_freeze(cfg)
    cfg["strategies"]["freeze"]["list"].append(extra)
    check_freeze(cfg)                                     # every setup listed: runs
    cfg["strategies"]["freeze"]["enabled"] = False
    cfg["strategies"]["freeze"]["list"] = []
    check_freeze(cfg)                                     # dial off: runs as today


def test_tried_counts_retired_and_trial():
    cfg = copy.deepcopy(CFG)
    cfg["strategies"]["retired"] = ["old_one"]
    cfg["strategies"]["trial"] = ["new_one"]
    t = tried_setups(cfg)
    assert "old_one" in t and "new_one" in t and set(cfg["strategies"]["enabled"]) <= set(t)


def _rows(cfg, t_value, with_block=True):
    n = cfg["data_check"]["strict"]["min_test_trades"]
    rows = []
    for i in range(3):
        mean = 10.0 if i == 0 else -5.0
        r = {"strategy": f"s{i}", "bucket": "b", "model": "m", "set": "test_FULL", "n": n, "expectancy_pct": mean,
             "std_pct": mean / t_value * np.sqrt(n)}
        if with_block:
            r.update(t_block=t_value, n_blocks=n)
        rows += [r, {"strategy": f"s{i}", "bucket": "b", "model": "m", "set": "train_FULL", "n": 200,
                     "expectancy_pct": 3.0}]
    return pd.DataFrame(rows)


def prereg_on(cfg=CFG, **kw):
    c = copy.deepcopy(cfg)
    c["data_check"]["strict"].update(enabled=True, multiple_testing_alpha=0.05)
    c["data_check"]["preregistered"].update(enabled=True, **kw)
    return c


def test_a_row_at_t_2_5_passes_today_but_not_the_preregistered_bar():
    labels = labelled(400)
    today = copy.deepcopy(CFG)
    today["data_check"]["strict"].update(enabled=True, multiple_testing_alpha=0.05)
    assert data_check.decide({}, labels, _rows(today, 2.5, False), TIERS, 0, ["A"], today)["verdict"] == "BUY"
    cfg = prereg_on()
    d = data_check.decide({}, labels, _rows(cfg, 2.5), TIERS, 0, ["A"], cfg)
    assert d["verdict"] == "NOT YET"
    assert any(i.startswith("pre-registered bar") for i in d["info"])
    min_t = cfg["data_check"]["preregistered"]["min_t"]
    assert data_check.decide({}, labels, _rows(cfg, min_t + 3), TIERS, 0, ["A"], cfg)["verdict"] == "BUY"


def test_bar_counts_every_setup_ever_tried():
    cfg = prereg_on()
    pre = cfg["data_check"]["preregistered"]
    res = _rows(cfg, 2.0)
    t = res[res["set"] == "test_FULL"]
    m_all = data_check._tried_count(t, res, cfg["data_check"]["strict"]["min_test_trades"], pre, cfg)
    assert m_all == len(tried_setups(cfg)) * len(cfg["labels"]["buckets"])
    cfg2 = copy.deepcopy(cfg)
    cfg2["data_check"]["preregistered"]["count_all_tried"] = False
    assert data_check._tried_count(t, res, cfg2["data_check"]["strict"]["min_test_trades"],
                                   cfg2["data_check"]["preregistered"], cfg2) == len(t)
    assert data_check._bar(pre, 10 ** 6) > pre["min_t"]   # huge search: the luck bar wins over min_t


def test_require_overlap_without_block_t_never_passes():
    cfg = prereg_on()
    d = data_check.decide({}, labelled(400), _rows(cfg, 50.0, with_block=False), TIERS, 0, ["A"], cfg)
    assert d["verdict"] == "NOT YET" and any("needs the overlap check" in i for i in d["info"])


def test_coach_prints_the_bar():
    cfg = prereg_on()
    d = data_check.decide({}, labelled(400), _rows(cfg, 2.5), TIERS, 0, ["A"], cfg)
    lines = coach.facts(pd.DataFrame(), d, None, 1, "x", 50)
    assert any(l.startswith("- Bar used: pre-registered bar") for l in lines)
