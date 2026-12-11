import numpy as np
import pandas as pd

from crowd_data import timeline_model as TM
from crowd_data.config import load_config

CFG = load_config()


def _world(seed=0, n=1000, tickers=("AAA", "BBB")):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2022-11-30", periods=n)
    frames, aux, rows = {}, {}, []
    for t in tickers:
        abn = rng.normal(0, 1.0, n)
        day = pd.DataFrame({"date": dates, "abn": abn, "adj_close": 100 + np.cumsum(abn)})
        frames[t] = (day, 1.0)
        aux[t] = (pd.Series(1.0, index=dates), pd.Series(np.nan, index=dates), pd.DataFrame({"report_date": dates[::60], "surprise_pct": 3.0}))
        for k, i in enumerate(range(30, n - 30, 25)):
            rows.append({"ticker": t, "accession": f"{t}{k}", "tier": "good" if k % 2 else "confirmed", "category": "C",
                         "pool": "GOOD_RESULTS" if k % 2 else "RESULTS_OUTLOOK", "era": "ai_race", "grade": 7.0, "day0": dates[i], "i": i,
                         "x0": 1.0, "fwd_1_5": float(rng.normal()), "label": "L", "current_version": True})
    objs = pd.DataFrame(rows)
    reg = pd.DataFrame({"date": dates, "semis_up": True, "market_up": True, "rel20": 0.0})
    return frames, aux, objs, reg


def test_runs_and_noise_is_not_green():
    frames, aux, objs, reg = _world()
    r = TM.run(CFG, frames, aux, objs, reg)
    assert r["n_test"] > 100 and r["rating"] in ("red", "yellow")      # pure noise must never rate green
    assert set(r["log_loss"]) == {"model", "coin", "base_rate", "counted_odds"}


def test_pressure_uses_no_future_event():
    frames, aux, objs, reg = _world(n=300, tickers=("AAA",))
    day, base = frames["AAA"]
    d1 = TM.dataset("AAA", day, base, objs[objs["i"] < 100], aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1])
    d2 = TM.dataset("AAA", day, base, objs, aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1])
    # adding LATER events must not change any earlier day's features
    assert np.allclose(d1.loc[:55, "good_p"], d2.loc[:55, "good_p"]) and np.allclose(d1.loc[:55, "bad_p"], d2.loc[:55, "bad_p"])


def test_repeat_event_counts_at_novelty_weight():
    frames, aux, objs, reg = _world(n=200, tickers=("AAA",))
    day, base = frames["AAA"]
    one = objs.iloc[[1]].assign(i=50, tier="confirmed", pool="RESULTS_OUTLOOK")
    two = pd.concat([one, one.assign(i=52, accession="z")])
    a = TM.dataset("AAA", day, base, one, aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1])
    b = TM.dataset("AAA", day, base, two, aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1])
    assert b.loc[52, "bad_p"] > a.loc[52, "bad_p"]
    # the repeat at weight 0.2 adds well under a full second event would (sub-additive 0.56 x 0.2 of the single)
    assert b.loc[52, "bad_p"] - a.loc[52, "bad_p"] < 0.6 * 0.7 * 0.5


def test_missing_iv_is_flagged_not_imputed_and_surprise_enters_once():
    frames, aux, objs, reg = _world(n=200, tickers=("AAA",))
    day, base = frames["AAA"]
    ev = objs[objs["pool"] == "GOOD_RESULTS"].iloc[[0]].assign(i=60)
    d = TM.dataset("AAA", day, base, ev, aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1])
    assert (d["iv_missing"] == 1.0).all() and (d["iv_pct"] == 0.0).all()
    assert d.loc[62, "surprise"] == 0.0 and d.loc[100, "surprise"] != 0.0 and "paper_vs_talk" in d


def test_regime_views_and_covariate_rule():
    frames, aux, objs, reg = _world()
    dates = frames["AAA"][0]["date"]
    blocks = pd.DataFrame({"date": dates, "TARIFF_WAR": ((dates >= "2025-04-03") & (dates < "2025-07-01")).astype(float),
                           "RATE_SHOCK": ((dates >= "2022-12-01") & (dates < "2022-12-20")).astype(float)})
    r = TM.run(CFG, frames, aux, objs, reg, blocks=blocks)
    v = r["regime_views"]
    assert v["all_days"]["days"] == v["block_days"]["days"] + v["excluding_block_days"]["days"]
    assert "RATE_SHOCK" not in r["block_covariates_used"]      # only 14 flagged sessions ever: reported, not modelled


def test_mood_columns_missing_flags_and_no_imputation():
    frames, aux, objs, reg = _world(n=200, tickers=("AAA",))
    day, base = frames["AAA"]
    ex = {"iv_atm": None, "pcr": None, "filed": pd.DatetimeIndex([day["date"].iloc[50], day["date"].iloc[51]])}
    d = TM.dataset("AAA", day, base, objs, aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1], ex)
    assert (d["pcr_missing"] == 1).all() and (d["pcr"] == 0).all() and (d["iv_runup_missing"] == 1).all()
    assert d.loc[51, "filing_burst"] == 2 and d.loc[100, "filing_burst"] == 0


def test_iv_runup_only_counts_into_an_anchor():
    frames, aux, objs, reg = _world(n=200, tickers=("AAA",))
    day, base = frames["AAA"]
    iv = pd.Series(np.linspace(0.3, 0.6, 200), index=day["date"])
    d = TM.dataset("AAA", day, base, objs, aux["AAA"][0], aux["AAA"][2], reg, CFG, aux["AAA"][1], {"iv_atm": iv})
    near = d["to_next_earn"] <= 10
    assert ((d["iv_runup_missing"] == 0) <= (near & (np.arange(len(d)) >= 10))).all()
    assert (d.loc[near & (np.arange(len(d)) >= 10), "iv_runup"] > 0).all()


def test_trial_two_runs_and_is_not_green_on_noise():
    frames, aux, objs, reg = _world()
    r = TM.run(CFG, frames, aux, objs, reg, mood=True)
    assert r["trial"] == 2 and r["rating"] in ("red", "yellow") and "fear_iv_percentile" in r["mood_coverage"]
