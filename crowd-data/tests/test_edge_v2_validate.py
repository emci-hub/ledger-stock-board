"""Edge Method v2 chunk 4: trade rule, stats by hand, planted signal found, noise rejected (dial validation off)."""
import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from crowd_data.edge_v2 import validate as V

from edge_v2_fixtures import cfg_on


def panel(signal=0.0, names=40, seed=0, start="2019-01-02", end="2026-11-01", step=10, noise=10.0):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, end)[::step]
    rows = []
    for d in dates:
        f = rng.normal(0, 3)                                  # common shock (same-date trades are correlated)
        for i in range(names):
            s = rng.normal()
            lab = signal * s + f + rng.normal(0, noise)
            rows.append({"ticker": f"T{i}", "group": "ai" if i < names // 2 else "control", "entry_date": d,
                         "exit_date": d + pd.Timedelta(days=14), "score_f1": s, "lag_score_f1": s + rng.normal(0, .3),
                         "dh_ret_full": lab, "dh_ret_half": lab + 1, "dh_ret_mid": lab + 2})
    return pd.DataFrame(rows)


def cfg(**kw):
    c = cfg_on("validation")
    c["edge_v2"]["validation"].update(placebos=40, bootstrap=400, **kw)
    return c


def test_top_quintile_and_f3_put_side_flipped():
    c = cfg()
    p = panel().assign(score_f3=lambda d: d["score_f1"], excess_ret=lambda d: d["dh_ret_full"])
    rows = V.trial_rows(p, "F3")
    tr = V.trades(rows, "F3", c)
    per = tr.groupby(["entry_date", "side"]).size().unstack()
    assert (per["CALL"] == 8).all() and (per["PUT"] == 8).all()   # 40 names -> fifths of 8
    put = tr[tr["side"] == "PUT"].iloc[0]
    src = rows[(rows["ticker"] == put["ticker"]) & (rows["entry_date"] == put["entry_date"])].iloc[0]
    assert put["ret_full"] == -src["full"]


def test_month_t_by_hand_and_holdout_kept_out():
    r = [1.0, 3.0, 2.0, 6.0]
    d = pd.to_datetime(["2021-01-05", "2021-01-20", "2021-02-03", "2021-03-03"])
    t, g = V.month_t(r, d)
    mean = 3.0
    sums = np.array([1 + 3 - 2 * mean, 2 - mean, 6 - mean])          # month sums of deviations: -2, -1, 3
    se = math.sqrt((sums ** 2).sum() * 3 / 2) / 4
    assert g == 3 and t == pytest.approx(mean / se)
    c = cfg()
    rows = V.trial_rows(panel(), "F1")
    w = V.in_window(rows, c)
    assert w["entry_date"].min() >= pd.Timestamp("2021-01-01")
    assert w["exit_date"].max() <= pd.Timestamp("2025-11-30")        # 2025-12-01 on is the closed holdout


def test_psr_dsr_and_pbo():
    assert V.psr(0.0, 100, 0.0, 3.0, 0.0) == pytest.approx(0.5)
    assert V.psr(0.2, 101, 0.0, 3.0, 0.0) == pytest.approx(norm.cdf(0.2 * 10 / math.sqrt(1 + 0.5 * 0.04)))
    assert V.dsr_threshold(1, 0.01) == 0 and V.dsr_threshold(100, 0.01) > V.dsr_threshold(10, 0.01) > 0
    rng = np.random.default_rng(1)
    noise = pd.DataFrame(rng.normal(0, 1, (96, 6)))
    good = noise.copy()
    good[0] += 1.0                                                     # one config truly better everywhere
    assert V.pbo_cscv(good) < 0.1
    avg = np.mean([V.pbo_cscv(pd.DataFrame(np.random.default_rng(k).normal(0, 1, (96, 6)))) for k in range(30)])
    assert 0.35 < avg < 0.65                                          # pure noise: overfit about half the time
    assert np.isnan(V.pbo_cscv(noise.iloc[:, :4]))                    # < 5 configs: not computed


def test_planted_signal_clears_the_bar_and_noise_does_not():
    c = cfg(min_bets=200)
    strong = V.evaluate(V.trial_rows(panel(signal=6.0), "F1"), "F1", 10, c, n_trials=50)
    ck = V.checks(strong, c, {"alpha_clears_bar": True, "bull_run_artifact": False})
    assert strong["t"] > strong["bar"] and strong["ci_lo"] > 0 and strong["placebo_p"] < 0.05
    assert ck["enough_bets"] and ck["positive_years"]
    assert V.verdict(strong, ck, c)[0].startswith("CANDIDATE")
    null = V.evaluate(V.trial_rows(panel(signal=0.0, seed=4), "F1"), "F1", 10, c, n_trials=50)
    ckn = V.checks(null, c, {"alpha_clears_bar": False, "bull_run_artifact": False})
    assert V.verdict(null, ckn, c)[0] != "CANDIDATE"
    assert null["mean_mid"] == pytest.approx(null["mean"] + 2)        # cost variants carried through


def test_underpowered_caps_at_not_yet_and_kill_rule():
    c = cfg(min_bets=10 ** 6)
    res = V.evaluate(V.trial_rows(panel(signal=6.0), "F1"), "F1", 10, c, n_trials=5, run_placebo=False)
    ck = V.checks(res, c, {"alpha_clears_bar": True, "bull_run_artifact": False})
    v, notes = V.verdict(res, ck, c)
    assert v == "UNDERPOWERED - NOT YET"
    weak = V.evaluate(V.trial_rows(panel(signal=0.0, noise=1.0, seed=7), "F1"), "F1", 10, cfg(), 5, run_placebo=False)
    _, notes = V.verdict(weak, V.checks(weak, c), c)
    assert any(n.startswith("KILL RULE") for n in notes)


def test_decile_table_regression_and_lag_ic():
    c = cfg()
    rows = V.trial_rows(panel(signal=6.0), "F1")
    tab, rho = V.decile_table(rows, c)
    assert len(tab) == 10 and rho > 0.9
    wf = V.walk_forward(rows, c)
    assert wf["ic"] > 0.1 and wf["years"] == 5
    li = V.lag_ic(rows, c)
    assert li["ic_now"] > 0.1 and not li["leak_flag"]
    leaky = rows.assign(lag_score=np.random.default_rng(2).normal(size=len(rows)))
    assert V.lag_ic(leaky, c)["leak_flag"]
