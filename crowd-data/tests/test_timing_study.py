"""Timing study: fixed contract, ask in / bid out, no look-ahead, rating caps, frozen claim count. Synthetic data only."""
from __future__ import annotations

import copy

import numpy as np
import pandas as pd
import pytest

from crowd_data import timing_study as TS
from crowd_data.config import load_config

BASE = load_config()
S = TS.settings(BASE)
FEE = TS.fee_per_share(BASE)


def _bars(n=500, seed=3):
    idx = pd.bdate_range("2023-06-01", periods=n)
    c = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.01, n)))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "adj_close": c}, index=idx)


def _chain(bars, bid=4.9, ask=5.1, skip=None):
    rows = []
    for d, c in bars["close"].items():
        if d < pd.Timestamp("2024-01-01") or (skip and skip(d)):
            continue
        fridays = [d + pd.Timedelta(days=x) for x in range(10, 60) if (d + pd.Timedelta(days=x)).weekday() == 4][:3]
        for e in fridays:
            for k in range(80, 121):
                for t in ("C", "P"):
                    rows.append((d, "AAA", e, float(k), t, bid, ask, (bid + ask) / 2, np.nan, np.nan, 0.4, 0.5, c, (e - d).days, "dolthub_options"))
    cols = ["date", "ticker", "expiry", "strike", "type", "bid", "ask", "mid", "volume", "open_interest", "iv", "delta", "underlying_close", "dte", "source"]
    return TS.Chain(pd.DataFrame(rows, columns=cols))


def _vix(bars):
    return pd.Series(15.0, index=bars.index)


def test_straddle_is_bought_at_ask_and_sold_at_bid_with_fees():
    bars = _bars()
    ch, idx = _chain(bars), bars.index
    iL = list(idx).index(pd.Timestamp("2024-09-17"))
    rows, why = TS.run_event(ch, idx, iL, bars, _vix(bars), S, FEE)
    assert why is None
    cost, out = 5.1 + 5.1 + 2 * FEE, 4.9 + 4.9 - 2 * FEE
    want = (out / cost - 1) * 100
    x2 = [r for r in rows if r["k"] == 1 and r["ref"] == 10 and r["exit"] == "X2"][0]
    assert x2["ret"] == pytest.approx(want)
    assert not [r for r in rows if r["k"] == 1 and r["exit"] == "X1"]      # no holding period for the control's X1


def test_an_arm_and_its_control_buy_the_same_expiry():
    bars = _bars()
    ch, idx = _chain(bars), bars.index
    iL = list(idx).index(pd.Timestamp("2024-09-17"))
    rows, _ = TS.run_event(ch, idx, iL, bars, _vix(bars), S, FEE)
    for ref in (5, 10, 14):
        ex = {r["expiry"] for r in rows if r["ref"] == ref and "expiry" in r}
        assert len(ex) <= 1
        assert all(e >= idx[iL] + pd.Timedelta(days=S["min_days_after"]) for e in ex)


def test_nothing_after_the_exit_day_can_change_a_trade():
    bars = _bars()
    ch, idx = _chain(bars), bars.index
    iL = list(idx).index(pd.Timestamp("2024-09-17"))
    a, _ = TS.run_event(ch, idx, iL, bars, _vix(bars), S, FEE)
    ch2 = _chain(bars)
    for key in [k for k in ch2.q if k[0] > idx[iL]]:
        ch2.q[key] = (0.01, 99.0)                                          # poison every quote after the anchor session
    b, _ = TS.run_event(ch2, idx, iL, bars, _vix(bars), S, FEE)
    assert [r["ret"] for r in a] == [r["ret"] for r in b]


def test_missing_quotes_drop_the_case_never_fill():
    bars = _bars()
    idx = bars.index
    iL = list(idx).index(pd.Timestamp("2024-09-17"))
    ch = _chain(bars, skip=lambda d: d == idx[iL - 14])
    rows, why = TS.run_event(ch, idx, iL, bars, _vix(bars), S, FEE)
    assert why is None and any(r["reason"] == "no_chain_day" and r["ref"] == 14 for r in rows)      # only the 14-session pairing is lost
    ch = _chain(bars, skip=lambda d: d == idx[iL])
    rows, _ = TS.run_event(ch, idx, iL, bars, _vix(bars), S, FEE)
    assert all(np.isnan(r["ret"]) for r in rows if r["exit"] == "X2")


def test_verdict_house_style():
    assert TS.verdict(10, 5.0, 1.0, 30) == "THIN"
    assert TS.verdict(40, 2.0, 0.5, 30) == "GREEN"
    assert TS.verdict(40, 2.0, -0.5, 30) == "YELLOW"
    assert TS.verdict(40, -2.0, -3.0, 30) == "RED"


def _claim(n=70, verdict="GREEN", tickers=12, share=0.1, halves=2, seen=True, basis="real"):
    return {"confirm": {"n": n, "verdict": verdict, "tickers": tickers, "max_share": share, "halves": halves}, "seen_sign_ok": seen, "quote_basis": basis}


@pytest.mark.parametrize("kw,fresh,pl,state", [
    ({}, True, True, "proven"),
    ({"n": 29}, True, True, "too_few"),
    ({"verdict": "RED"}, True, True, "no_edge"),
    ({"n": 45}, True, True, "early"),
    ({"basis": "proxy"}, True, True, "early"),
    ({"tickers": 3}, True, True, "early"),
    ({"share": 0.4}, True, True, "early"),
    ({"seen": False}, True, True, "early"),
    ({}, False, True, "early"),
    ({}, True, None, "early"),
    ({"verdict": "YELLOW"}, True, True, "early"),
])
def test_rating_is_the_lowest_gate(kw, fresh, pl, state):
    assert TS.rate(_claim(**kw), S, fresh, pl)["state"] == state


def test_claim_count_and_frozen_hash():
    assert S["claims_frozen"] == 24
    assert S["frozen_hash"] == TS.config_hash(BASE)
    c2 = copy.deepcopy(BASE)
    c2["timing_study"]["offsets"] = [14, 10, 5, 2]
    assert TS.config_hash(c2) != S["frozen_hash"]


def test_only_2024_plus_option_years_are_read():
    assert min(S["years"]) == 2024 and S["data_start"] >= "2024-01-01"


def test_boot_lower_is_deterministic_and_below_mean():
    v = np.array([1.0, 2.0, 3.0, -1.0, 4.0, 2.5] * 10)
    w = np.repeat(np.arange(12), 5)
    a, b = TS.boot(v, w, 200, 1, 0.05), TS.boot(v, w, 200, 1, 0.05)
    assert a == b and a < v.mean()


def _e2e_root(tmp_path):
    bars = _bars(n=900)
    st = tmp_path / "store"
    (st / "stocks").mkdir(parents=True)
    (st / "earnings").mkdir()
    out = bars.reset_index().rename(columns={"index": "date"})
    out.to_parquet(st / "stocks" / "AAA.parquet")
    idx = bars.index
    rep = [idx[i] for i in range(300, 880, 63)]
    pd.DataFrame({"report_date": rep, "when": "After market close"}).to_parquet(st / "earnings" / "AAA.parquet")
    ch = _chain(bars)
    df = pd.concat([g for g in [pd.DataFrame([(d, *r) for d, r in []])]], ignore_index=True) if False else None
    rows = []
    for d, g in ch.by_day.items():
        rows.append(g)
    allq = pd.concat(rows, ignore_index=True)
    for y, g in allq.groupby(allq["date"].dt.year):
        p = st / "options" / "dolthub_options" / "AAA"
        p.mkdir(parents=True, exist_ok=True)
        g.to_parquet(p / f"{y}.parquet")
    pd.DataFrame({"observation_date": idx, "VIXCLS": 15.0}).to_csv((st / "macro").mkdir() or st / "macro" / "VIXCLS.csv", index=False)
    return tmp_path


def test_end_to_end_counts_drops_and_rates_nothing_above_its_gates(tmp_path):
    root = _e2e_root(tmp_path)
    cfg = copy.deepcopy(BASE)
    cfg["timing_study"]["frozen_hash"] = TS.config_hash(cfg)
    res = TS.run(root, cfg, ["AAA"], as_of="2026-12-18", log=lambda *_: None)
    ids = {c["id"]: c for c in res["claims"]}
    assert "P3_earnings_k10_X2_vs_control" in ids and "P3_placebo_earnings_k10_X2_vs_control" in ids
    # one ticker, a handful of events, identical flat quotes: nothing can be above 'too few'
    assert all(c["rating"]["state"] in ("too_few", "no_edge") for c in res["claims"])
    c = ids["P3_earnings_k14_X1_abs"]
    assert c["confirm"]["tickers"] == 1 and c["confirm"]["n"] >= 1
    assert (root / cfg["timing_study"]["out_dir"] / "timing_report.md").exists()


def test_run_refuses_a_changed_rule(tmp_path):
    cfg = copy.deepcopy(BASE)
    cfg["timing_study"]["frozen_hash"] = "0" * 16
    with pytest.raises(SystemExit):
        TS.run(tmp_path, cfg, ["AAA"], log=lambda *_: None)


def test_card_uses_a_chain_newer_than_the_bars_and_says_no_quote_instead_of_none():
    from crowd_data import timing_card as TC
    bars = _bars()
    ch = _chain(bars)
    late = bars.index[-1] + pd.Timedelta(days=3)
    g = ch.by_day[bars.index[-1]].copy()
    g["date"] = late
    ch2 = TS.Chain(pd.concat([ch.by_day[d] for d in ch.by_day] + [g], ignore_index=True))
    out = TC.iv_vs_realized(ch2, bars, S)
    assert out["available"] and out["chain_day"] == str(late.date())
    tr = pd.DataFrame([{"ticker": "AAA", "anchor": "earnings", "landing": pd.Timestamp("2025-02-03"), "move_pct": 4.0, "k": 1, "ref": 10, "exit": "X2", "mid_over_und": np.nan}])
    pa = TC.past_anchors(tr, "AAA")
    assert pa == [{"day": "2025-02-03", "move_pct": 4.0, "straddle_pct": None}]
