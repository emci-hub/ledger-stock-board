import copy

import numpy as np
import pandas as pd

from crowd_data import model_suite, scoreboard
from crowd_data.config import load_config
from crowd_data.train_baseline import FEATURES

from fixtures import all_strategies_cfg  # noqa: E402

CFG = all_strategies_cfg()


def synth_labels(n=1600, signal=0.0, seed=3):
    """Labelled signals 2019..holdout. With signal > 0 the first feature really predicts the win."""
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime(rng.choice(pd.bdate_range("2019-01-02", "2025-10-01"), n)).sort_values()
    x = rng.normal(size=(n, len(FEATURES)))
    p = 1 / (1 + np.exp(-(signal * x[:, 0] - 0.3)))
    win = rng.random(n) < p
    df = pd.DataFrame(x, columns=FEATURES)
    strategies = CFG["strategies"]["enabled"]
    df["strategy"] = rng.choice(strategies, n)
    df["direction"] = rng.choice(["C", "P"], n)
    df["bucket"] = rng.choice(list(CFG["labels"]["buckets"]), n)
    df["ticker"] = rng.choice(["AAA", "BBB", "CCC"], n)
    df["signal_date"] = dates
    df["exit_date"] = dates + pd.Timedelta(days=20)
    df["return_pct"] = np.where(win, rng.uniform(5, 100, n), -rng.uniform(5, 50, n))
    df["outcome"] = np.where(win, "target", "stop")
    return df


TIERS = pd.DataFrame({"ticker": ["AAA", "BBB", "CCC"], "tier": ["FULL"] * 3})


def cfg_on():
    c = copy.deepcopy(CFG)
    c["model"]["suite"]["enabled"] = True
    return c


def test_folds_are_purged_and_never_touch_the_holdout():
    cfg = cfg_on()
    df = model_suite.usable(synth_labels(), TIERS, cfg)
    holdout = pd.Timestamp(cfg["training"]["holdout_start"])
    seen = 0
    for start, tr, te in model_suite.folds(df, cfg):
        seen += 1
        assert (tr["exit_date"] < start).all()                 # no training label overlaps the test year
        assert (te["signal_date"] >= start).all() and (te["exit_date"] < holdout).all()
    assert seen >= 3


def test_pure_noise_keeps_counted_odds():
    cfg = cfg_on()
    suite = model_suite.run(synth_labels(signal=0.0), TIERS, cfg)
    for b in cfg["labels"]["buckets"]:
        assert suite[b]["winner"] in model_suite.COUNTED, suite[b]["why"]
        for e in ("counted", "counted_shrunk", *cfg["model"]["suite"]["models"]):
            assert e in suite[b]["engines"]


def test_real_signal_lets_a_model_win_and_stay_calibrated():
    cfg = cfg_on()
    suite = model_suite.run(synth_labels(n=4000, signal=1.5), TIERS, cfg)
    for b in cfg["labels"]["buckets"]:
        assert suite[b]["winner"] in cfg["model"]["suite"]["models"], suite[b]["why"]
        w = suite[b]["engines"][suite[b]["winner"]]
        assert w["auc"] > 0.6 and w["ece_pct"] < 10
    assert "winner" in model_suite.to_markdown(suite, cfg)


def test_scoreboard_lists_jobs_coverage_and_test_record_from_config():
    cfg = cfg_on()
    lab = synth_labels()
    suite = model_suite.run(lab, TIERS, cfg)
    specs = {"expiry_7_14": "dte_7_14", "expiry_30_45": "dte_30_45"}
    board = scoreboard.build(lab, TIERS, cfg, "abc", specs, suite)
    assert board["schema"] == scoreboard.SCHEMA and board["paper_only"] is True
    sp = board["specialists"][0]
    b = cfg["labels"]["buckets"][sp["bucket"]]
    assert f"{b['min_dte']}-{b['max_dte']} days" in sp["job"]
    assert sp["tickers"] == ["AAA", "BBB", "CCC"] and sp["test"]["n"] > 0
    assert sp["odds_engine"]["name"] == suite[sp["bucket"]]["winner"]
    assert len(sp["strategies"]) == len(cfg["strategies"]["enabled"]) and sp["strategies"][0]["job"]
    off = scoreboard.build(lab, TIERS, CFG, "abc", specs, None)
    assert off["specialists"][0]["odds_engine"]["name"] == "counted"


def test_coach_report_fills_facts_and_leaves_judgement_to_the_coach(tmp_path):
    from crowd_data import coach
    res = pd.DataFrame([{"strategy": "s", "bucket": "b", "model": "m", "set": "test_FULL", "n": 80,
                         "win_rate": 0.5, "expectancy_pct": 12.0},
                        {"strategy": "t", "bucket": "b", "model": "m", "set": "test_FULL", "n": 5,
                         "win_rate": 1.0, "expectancy_pct": 99.0}])
    log = tmp_path / "trial_log.csv"
    pd.DataFrame([{"run_at": 1}, {"run_at": 2}]).to_csv(log, index=False)
    lines = coach.facts(res, {"verdict": "NOT YET", "triggers": ["x"]}, None, coach.trials_so_far(log), "k", 50)
    md = coach.to_markdown(lines)
    assert "**2**" in md and "+12.0%" in md and "+99.0%" not in md      # thin rows never headline
    assert "The one change for next round" in md and "_coach writes here_" in md


def test_feature_missing_everywhere_does_not_crash_any_model():
    """Open interest exists only for SPY/QQQ/IWM: on single stocks the column is all missing."""
    from crowd_data.train_baseline import evaluate
    lab = synth_labels()
    lab["oi_atm"] = np.nan
    res = evaluate(lab, TIERS, CFG)
    assert (res["model"] == "gradient_boosting").any()
    suite = model_suite.run(lab, TIERS, cfg_on())
    assert all(b["engines"] for b in suite.values())


def test_expected_value_take_rule_takes_low_chance_high_payoff_signals():
    from crowd_data.train_baseline import take_mask
    cfg = copy.deepcopy(CFG)
    p = np.array([0.30, 0.40, 0.55])
    cfg["model"]["take_rule"] = "probability"
    assert take_mask(p, cfg, (100.0, -45.0)).tolist() == [False, False, True]          # probability rule: chance >= 0.5
    cfg["model"]["take_rule"] = "expected_value"
    assert take_mask(p, cfg, (100.0, -45.0)).tolist() == [False, True, True]           # 0.4x100 - 0.6x45 = +13
    assert not take_mask(p, cfg, None).any()                                            # no history: take nothing
    suite = model_suite.run(synth_labels(n=2000, signal=1.0), TIERS, {**cfg_on(), "model": {**cfg_on()["model"], "take_rule": "expected_value"}})
    assert any(e["taken_n"] for b in suite.values() for e in b["engines"].values())
