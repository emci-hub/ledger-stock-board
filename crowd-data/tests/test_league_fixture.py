import copy

import numpy as np
import pandas as pd

from crowd_data import league_fixture as LF
from crowd_data import league_timeline as TL
from crowd_data.config import load_config

CFG = load_config()
ASOF = pd.Timestamp(CFG["league"]["anchor"]["fixture"]["asof"])


def _bars(seed, n=700):
    idx = pd.bdate_range(end=ASOF + pd.offsets.BDay(3), periods=n)
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + r.normal(0, 0.01, n))
    return pd.DataFrame({"open": c * (1 + r.normal(0, .002, n)), "high": c * (1 + r.uniform(0, .02, n)), "low": c * (1 - r.uniform(0, .02, n)), "close": c}, index=idx)


def _news(poison=False):
    idx = pd.bdate_range("2026-01-05", ASOF - pd.offsets.BDay(2))
    rows = [{"ticker": "NVDA", "time": pd.Timestamp(d, tz="UTC") + pd.Timedelta(hours=15), "headline": "Executive to testify at hearing"} for d in idx[::3]]
    late = [{"ticker": "NVDA", "time": pd.Timestamp("2026-12-10 15:00", tz="UTC"), "headline": "Jensen testifies at House hearing"}] * 3
    return pd.DataFrame(rows + (late if poison else []))


def _fx(bars, news, tmp_path, opt=None):
    b = {"NVDA": bars["NVDA"], "SPY": bars["SPY"]}
    return LF.frozen_doors(tmp_path, CFG, b, news, opt, lambda fb: pd.DataFrame(columns=["pillar", "name", "n", "weight"]))


def test_freeze_cuts_bars_news_and_options_and_later_data_cannot_change_the_output(tmp_path):
    bars = {"NVDA": _bars(1), "SPY": _bars(2)}
    calls = []
    def opt(store, t, c, years=None):
        d = pd.bdate_range(ASOF - pd.offsets.BDay(3), ASOF + pd.offsets.BDay(2))
        rows = []
        for dt in d:
            for typ in ("C", "P"):
                rows.append({"date": dt, "ticker": t, "expiry": ASOF + pd.Timedelta(days=9), "strike": 100.0, "type": typ, "bid": 4.0 if dt <= ASOF else 99.0, "ask": 4.2 if dt <= ASOF else 99.5, "underlying_close": 100.0})
        calls.append(1)
        return pd.DataFrame(rows)
    a = _fx(bars, _news(False), tmp_path, opt)
    poisoned = {k: v.copy() for k, v in bars.items()}
    for k in poisoned:
        poisoned[k].loc[poisoned[k].index > ASOF, ["open", "high", "low", "close"]] *= 5.0       # absurd future prices
    b = _fx(poisoned, _news(True), tmp_path, opt)                                                 # plus Dec 10 headlines
    ea = a["doc"]["by_ticker"]["NVDA"]["events"][0]
    eb = b["doc"]["by_ticker"]["NVDA"]["events"][0]
    assert ea["text"] == eb["text"] and ea["state"] == "wait" == eb["state"]                      # the output cannot see anything after the freeze
    assert a["last_bar"] == str(ASOF.date()) and ea["implied"]["pct"] == round((4.1 + 4.1) / 100 * 100, 2) and ea["implied"]["asof"] == str(ASOF.date())


def test_grade_names_the_door_and_checks_estimate_against_actual(tmp_path):
    bars = {"NVDA": _bars(1), "SPY": _bars(2)}
    fz = _fx(bars, _news(False), tmp_path)
    g = LF.grade(fz, bars, CFG, None, tmp_path)
    assert g["state"] == "wait" and g["door_happened"] in ("good", "bad") and "actual_minus_estimate_pct" in g and g["frozen_as_of"] == CFG["league"]["anchor"]["fixture"]["asof"]
    thin = copy.deepcopy(fz)
    thin["doc"]["by_ticker"]["NVDA"]["events"][0]["doors"] = {"n": 2, "thin": True}
    assert "nothing to grade" in LF.grade(thin, bars, CFG, None, tmp_path)["grade"]


def test_earnings_backtest_is_walk_forward_and_reports_brier_against_the_coin(tmp_path):
    bars = {"AAA": _bars(3, 900), "SPY": _bars(4, 900)}
    st = tmp_path / "store" / "earnings"
    st.mkdir(parents=True)
    dates = bars["AAA"].index[40::50][:16]
    pd.DataFrame({"report_date": dates, "when": ["after close"] * len(dates)}).to_parquet(st / "AAA.parquet")
    bt = LF.earnings_backtest(tmp_path, CFG, bars, ["AAA"])
    n_prior_min = CFG["league"]["anchor"]["timeline"]["min_n_doors"]
    assert bt["n"] == len(dates) - n_prior_min and 0 <= bt["brier"] <= 1 and bt["brier_coin"] == 0.25 and bt["thin"] is True
    assert bt["reliability"]["cases"].sum() == bt["n"] and 0 <= bt["inside_prior_min_max"] <= 1
