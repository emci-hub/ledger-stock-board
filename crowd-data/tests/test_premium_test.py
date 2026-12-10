"""Edge-reset chunk D: defined-risk premium-selling paper test (dial premium_test, default off). Report only."""
import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import premium_test as pt
from crowd_data.config import load_config

from fixtures import all_strategies_cfg  # noqa: E402

CFG = all_strategies_cfg()


def on(**kw):
    c = copy.deepcopy(CFG)
    c["premium_test"].update(enabled=True, **kw)
    return c


def test_dial_ships_off():
    assert pt.enabled(load_config()) is False


def _stock(n=40, price=100.0):
    d = pd.bdate_range("2021-01-04", periods=n)
    return pd.DataFrame({"date": d, "close": price, "adj_close": price})


def _chain(day, exp, quotes, dte=38):
    """quotes: {(strike, type): (bid, ask)}"""
    return [{"date": day, "ticker": "AAA", "expiry": exp, "strike": float(k), "type": t, "bid": b, "ask": a,
             "mid": (a + b) / 2, "dte": dte, "iv": 0.3} for (k, t), (b, a) in quotes.items()]


ENTRY = {(95, "P"): (1.00, 1.10), (90, "P"): (0.40, 0.50), (105, "C"): (0.90, 1.00), (110, "C"): (0.30, 0.40),
         (100, "P"): (3.0, 3.2), (100, "C"): (3.0, 3.2)}


def _fee(cfg):
    return cfg["labels"]["fee_per_contract"] / cfg["labels"]["contract_multiplier"]


def test_put_spread_credit_and_max_loss_by_hand():
    cfg = on(short_otm_pct=5, wing_width_pct=5)
    s = _stock()
    d0 = s["date"].iloc[0]
    ch = pd.DataFrame(_chain(d0, d0 + pd.Timedelta(days=38), ENTRY))
    tr = pt.open_trade(ch, 100.0, "put_spread", cfg)
    credit = 1.00 - 0.50 - 2 * _fee(cfg)                     # sell 95P at the bid, buy 90P at the ask
    assert tr["legs"] == [("P", 95.0, 90.0)]
    assert tr["credit"] == pytest.approx(credit) and tr["max_loss"] == pytest.approx(5 - credit)
    ic = pt.open_trade(ch, 100.0, "iron_condor", cfg)
    assert ic["credit"] == pytest.approx(credit + 0.90 - 0.40 - 2 * _fee(cfg))


def test_missing_leg_quote_means_no_entry():
    cfg = on(short_otm_pct=5, wing_width_pct=5)
    d0 = _stock()["date"].iloc[0]
    q = {k: v for k, v in ENTRY.items() if k != (90, "P") and k[1] == "P"}
    q[(80, "P")] = (np.nan, np.nan)
    ch = pd.DataFrame(_chain(d0, d0 + pd.Timedelta(days=38), q))
    assert pt.open_trade(ch, 100.0, "put_spread", cfg) is None


def test_exits_at_take_profit_with_bid_ask_close_and_never_overlaps():
    cfg = on(structures=["put_spread"], short_otm_pct=5, wing_width_pct=5, entry_every_days=1)
    s = _stock(n=30)
    exp = s["date"].iloc[0] + pd.Timedelta(days=38)
    rows = []
    for i, d in enumerate(s["date"]):
        q = dict(ENTRY) if i == 0 else {(95, "P"): (0.10, 0.15), (90, "P"): (0.05, 0.10), (100, "P"): (2, 2.2),
                                         (100, "C"): (2, 2.2)}
        rows += _chain(d, exp, q, dte=38 - i)
    trades = pt.ticker_trades("AAA", s, pd.DataFrame(rows), cfg)
    t0 = trades.iloc[0]
    fee = _fee(cfg)
    credit = 1.00 - 0.50 - 2 * fee
    close = 0.15 - 0.05 + 2 * fee                             # buy short back at the ask, sell long at the bid
    assert t0["outcome"] == "target" and t0["exit_date"] == s["date"].iloc[1]
    assert t0["return_on_risk_pct"] == pytest.approx((credit - close) / (5 - credit) * 100)
    ent = pd.to_datetime(trades["entry_date"]).tolist()
    ex = pd.to_datetime(trades["exit_date"]).tolist()
    assert all(ent[k + 1] > ex[k] for k in range(len(ent) - 1) if pd.notna(ex[k]))   # no overlap per ticker


def test_summary_rows_bar_and_cheap_rich_split():
    cfg = on()
    rng = np.random.default_rng(1)
    d = pd.bdate_range("2021-01-04", periods=300)
    trades = pd.DataFrame({"ticker": rng.choice(["SPY", "AAA"], 300), "structure": "put_spread",
                           "entry_date": d, "outcome": "timeout", "return_on_risk_pct": rng.normal(2, 30, 300)})
    cr = pd.DataFrame({"ticker": trades["ticker"], "date": trades["entry_date"], "pred_gap": rng.normal(0, 1, 300)})
    rows = pt.summarize(trades, cfg, cr)
    assert {r["group"] for r in rows} == {"all", "ETF", "single names"}
    assert {r["vol_call"] for r in rows} == {None, "cheap", "rich"}
    assert all(r["bar"] >= cfg["data_check"]["preregistered"]["min_t"] for r in rows)
    md = pt.to_markdown(rows, trades, cfg)
    assert "rule 8" in md and "clears bar" in md
    assert pt.summarize(pd.DataFrame(), cfg) == []


def test_other_expiries_and_repeated_rows_on_a_day_do_not_break_the_close():
    """emci's round 6 run: a day's chain has the same strike+type on several expiries (and repeats), which made
    the close lookup return many rows and crash. Only the trade's own expiry counts."""
    cfg = on(structures=["put_spread"], short_otm_pct=5, wing_width_pct=5, entry_every_days=1)
    s = _stock(n=10)
    exp, other = s["date"].iloc[0] + pd.Timedelta(days=38), s["date"].iloc[0] + pd.Timedelta(days=70)
    rows = []
    for i, d in enumerate(s["date"]):
        q = dict(ENTRY) if i == 0 else {(95, "P"): (0.10, 0.15), (90, "P"): (0.05, 0.10)}
        rows += _chain(d, exp, q, dte=38 - i)
        rows += _chain(d, exp, q, dte=38 - i)                                      # repeated rows
        rows += _chain(d, other, {(95, "P"): (9.0, 9.5), (90, "P"): (8.0, 8.5)}, dte=70 - i)   # another expiry
    trades = pt.ticker_trades("AAA", s, pd.DataFrame(rows), cfg)
    fee = _fee(cfg)
    credit = 1.00 - 0.50 - 2 * fee
    t0 = trades.iloc[0]
    assert t0["outcome"] == "target" and t0["credit"] == pytest.approx(credit)
    assert t0["return_on_risk_pct"] == pytest.approx((credit - (0.15 - 0.05 + 2 * fee)) / (5 - credit) * 100)
