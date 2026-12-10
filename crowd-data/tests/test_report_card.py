"""Edge-reset chunk B: report card (A-F honesty grade). Dial ships off; cut-offs come from config."""
import copy

import pandas as pd

from crowd_data import model_suite, report_card
from crowd_data.config import load_config

from test_model_suite import TIERS, cfg_on, synth_labels


def on(cfg=None):
    c = copy.deepcopy(cfg or cfg_on())
    c["report_card"]["enabled"] = True
    return c


def test_dial_ships_off():
    assert report_card.enabled(load_config()) is False


def test_grade_follows_config_cutoffs():
    cfg = on()
    s = cfg["report_card"]
    n = s["min_cases"]
    top = s["grades"][0]
    assert report_card.grade(top["max_ece_pct"], top["min_skill"], n, cfg) == top["grade"]
    assert report_card.grade(top["max_ece_pct"], top["min_skill"] - 0.001, n, cfg) != top["grade"]  # less skill
    assert report_card.grade(top["max_ece_pct"] + 0.01, top["min_skill"], n, cfg) != top["grade"]  # bigger gap
    assert report_card.grade(10 ** 6, None, n, cfg) == s["grades"][-1]["grade"]                    # catch-all
    assert report_card.grade(top["max_ece_pct"], None, n, cfg) != top["grade"]                     # no skill number


def test_thin_group_gets_no_grade():
    cfg = on()
    assert report_card.grade(0.0, 1.0, cfg["report_card"]["min_cases"] - 1, cfg) is None
    assert report_card.grade(None, 1.0, 10 ** 6, cfg) is None


def test_backtest_grades_every_engine_and_marks_the_one_in_use():
    cfg = on()
    suite = model_suite.run(synth_labels(signal=0.0), TIERS, cfg)
    rows = report_card.backtest(suite, cfg)
    assert {r["engine"] for r in rows} >= {"counted", *cfg["model"]["suite"]["models"]}
    for b, v in suite.items():
        if v["engines"]:
            assert [r["engine"] for r in rows if r["bucket"] == b and r["in_use"]] == [v["winner"]]
    md = report_card.to_markdown(rows, None, cfg)
    assert "Backtest" in md and "Live" not in md
    assert all(r["bucket"] for r in report_card.block(rows))


def test_live_rows_from_closed_ticket_pairs():
    cfg = on()
    n = cfg["report_card"]["min_cases"]
    pairs = pd.DataFrame({"line": ["double"] * n, "stated": [30.0] * n,
                          "happened": [True] * (n * 3 // 10) + [False] * (n - n * 3 // 10),
                          "picked": [True] * n, "date": ["2026-01-01"] * n})
    rows = report_card.live(pairs, cfg)
    assert rows[0]["line"] == "double" and rows[0]["ece_pct"] < 1 and rows[0]["grade"] is not None
    assert report_card.live(pd.DataFrame(), cfg) == []
    assert "No closed tickets yet." in report_card.to_markdown([], [], cfg)
