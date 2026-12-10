"""Edge-reset chunk C: vol target, cheap or rich (dial vol_target, default off). Report only."""
import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import vol_target as vt
from crowd_data.config import load_config
from crowd_data.move_model import MOVE_FEATURES

from fixtures import all_strategies_cfg  # noqa: E402
from test_training import options_for, synthetic_stock

CFG = all_strategies_cfg()


def on(**kw):
    c = copy.deepcopy(CFG)
    c["vol_target"].update(enabled=True, min_dte=30, max_dte=45, target_dte=38, **kw)
    return c


def test_dial_ships_off():
    assert vt.enabled(load_config()) is False


def test_rows_measure_realized_vol_and_straddle_by_hand():
    s = synthetic_stock(n=200)
    o = options_for(s)
    cfg = on(horizons=[5])
    rows = vt.ticker_rows("SPY", s, o, cfg)
    r = rows.iloc[10]
    i = s.index[s["date"] == r["date"]][0]
    lr = np.log(s["adj_close"]).diff().to_numpy()
    want = np.std(lr[i + 1:i + 6], ddof=1) * np.sqrt(252)
    assert r["rv_5"] == pytest.approx(want)
    assert r["gap_5"] == pytest.approx(want - r["iv_atm"])
    assert r["end_5"] == s["date"].iloc[i + 5]
    assert rows["rv_5"].iloc[-5:].isna().all()                       # not known yet: unknown, never 0
    # options_for quotes a contract only on its first day and the next calendar day, so day t+5 has no quote
    # for the straddle bought on day t: the return must be missing, not guessed.
    assert rows["straddle_ret_5"].isna().all()


def test_straddle_return_uses_ask_in_and_bid_out():
    s = synthetic_stock(n=60)
    d0, d1 = s["date"].iloc[10], s["date"].iloc[11]
    k = float(round(s["close"].iloc[10]))
    exp = d0 + pd.Timedelta(days=38)
    base = dict(ticker="SPY", expiry=exp, strike=k, volume=np.nan, open_interest=1.0, iv=0.3, delta=0.5,
                underlying_close=s["close"].iloc[10], source="t")
    o = pd.DataFrame([{**base, "date": d0, "type": t, "bid": 2.0, "ask": 2.2, "mid": 2.1, "dte": 38} for t in "CP"] +
                     [{**base, "date": d1, "type": t, "bid": 3.0, "ask": 3.2, "mid": 3.1, "dte": 37} for t in "CP"])
    cfg = on(horizons=[1])
    rows = vt.ticker_rows("SPY", s, o, cfg)
    fee = cfg["labels"]["fee_per_contract"] / cfg["labels"]["contract_multiplier"]
    r = rows[rows["date"] == d0].iloc[0]
    assert r["straddle_ret_1"] == pytest.approx(((3.0 + 3.0 - 2 * fee) / (2.2 + 2.2 + 2 * fee) - 1) * 100)


def test_rows_never_look_ahead():
    s = synthetic_stock(n=200)
    cfg = on(horizons=[5])
    rows = vt.ticker_rows("SPY", s, options_for(s), cfg)
    cut = s["date"].iloc[120]
    b = s.copy()
    b.loc[b["date"] > cut, ["adj_close", "close", "adj_high"]] *= 3
    rb = vt.ticker_rows("SPY", b, options_for(s), cfg)
    feats = [c for c in MOVE_FEATURES if c in rows]
    pd.testing.assert_frame_equal(rows.loc[rows["date"] <= cut, feats].reset_index(drop=True),
                                  rb.loc[rb["date"] <= cut, feats].reset_index(drop=True))


def _planted(n=6000, seed=5):
    rng = np.random.default_rng(seed)
    dates = pd.to_datetime(rng.choice(pd.bdate_range("2019-01-02", "2025-10-31"), n))
    df = pd.DataFrame({"ticker": "AAA", "date": dates, "iv_atm": rng.uniform(0.2, 0.6, n)})
    for f in MOVE_FEATURES:
        if f != "iv_atm":
            df[f] = rng.normal(0, 1, n)
    df["gap_20"] = 0.1 * df["ret_5"] + rng.normal(0, 0.03, n)        # the pattern lives in ret_5
    df["end_20"] = df["date"] + pd.Timedelta(days=28)
    df["straddle_ret_20"] = 50 * df["gap_20"] + rng.normal(0, 5, n)
    return df


def test_model_finds_a_planted_pattern_out_of_sample_and_beats_naive():
    cfg = on(horizons=[20], min_train_rows=200)
    res = vt.run(_planted(), cfg)
    r = res["horizons"][20]
    assert r["model"]["spearman"] > 0.5 and r["model"]["spearman"] > (r["naive"]["spearman"] or 0)
    d = r["deciles"]
    assert len(d) == cfg["vol_target"]["deciles"] and d[-1]["straddle_avg_pct"] > d[0]["straddle_avg_pct"]
    pred = vt.predictions(_planted(), cfg)
    hold = pd.Timestamp(cfg["training"]["holdout_start"])
    assert (pd.to_datetime(pred["date"]) >= pd.Timestamp(cfg["model"]["suite"]["walk_forward_start"])).all()
    assert (pd.to_datetime(pred["date"]) < hold).all()
    md = vt.to_markdown(res, cfg)
    assert "cheap or rich" in md and "Long straddle" in md
    ls = {x["when"]: x for x in r["long_straddle"]}
    assert ls["only when cheap"]["avg_pct"] > ls["every day"]["avg_pct"]      # planted: cheap calls pay more
    assert ls["only when cheap"]["n"] < ls["every day"]["n"]


def test_empty_rows_give_an_empty_report():
    res = vt.run(pd.DataFrame(), on())
    assert res["horizons"] == {} and "Not enough rows" in vt.to_markdown(res, on())
