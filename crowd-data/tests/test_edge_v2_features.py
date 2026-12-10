"""Edge Method v2 chunk 3: features known at the entry close, scores, leak detector inputs."""
import numpy as np
import pandas as pd
import pytest

from crowd_data.edge_v2 import features as F

from edge_v2_fixtures import cfg_on, chain, stock


def test_features_ignore_everything_after_the_entry_day():
    cfg = cfg_on("labels")
    s = stock(n=320)
    o = chain(s)
    d = s["date"].iloc[300]
    full = F.ticker_features("ABC", s, o, None, [d], cfg).iloc[0]
    cut = F.ticker_features("ABC", s[s["date"] <= d], o[o["date"] <= d], None, [d], cfg).iloc[0]
    for c in F.FEATURES:
        assert cut[c] == pytest.approx(full[c], nan_ok=True), c
    assert np.isfinite(full["mom_12_1"]) and np.isfinite(full["rv_20"])


def test_returns_and_callput_gap_by_hand():
    cfg = cfg_on("labels")
    s = stock(n=30, closes=np.linspace(100, 129, 30))
    o = chain(s)
    o.loc[o["type"] == "C", "iv"] = 0.35                   # calls 5 vol points over puts
    r = F.ticker_features("ABC", s, o, None, [s["date"].iloc[25]], cfg).iloc[0]
    assert r["ret_5"] == pytest.approx((125 / 120 - 1) * 100)
    assert r["rev_5"] == pytest.approx(-r["ret_5"])
    assert r["callput_iv_gap"] == pytest.approx(0.05)
    assert np.isnan(r["mom_12_1"])                          # fewer than 252 days: null, not 0
    assert r["rel_spread"] == pytest.approx(0.2 / 4.1 * 100)


def test_scores_and_lag_columns():
    cfg = cfg_on("labels")
    s = stock(n=80)
    o = chain(s)
    dates = list(s["date"].iloc[[30, 40]])
    out = F.with_lag("ABC", s, o, None, dates, cfg)
    assert set(f"lag_{c}" for c in F.SCORE_INPUTS) <= set(out.columns)
    p = pd.DataFrame({"entry_date": ["d"] * 3, "iv_rv_gap": [0.1, -0.2, 0.0], "term_slope": [1, 2, 3],
                      "callput_iv_gap": [0.01, 0.02, 0.03], "skew": [0.05, 0.01, 0.06],
                      **{f"lag_{c}": [0, 0, 0] for c in F.SCORE_INPUTS}})
    sc = F.scores(p)
    assert list(sc["score_f1"]) == [-0.1, 0.2, -0.0]
    assert sc["score_f3"].idxmax() == 1                      # highest call-put gap rank... and lowest skew
