"""League checks 2 and 3 (JUDGE-PREREG): month stability, within-ticker timing vs name-picking, and the strangle / NO TRADE options judge replay on REAL bid/ask.
Thresholds come from config, never copied here."""
from __future__ import annotations

import copy
import math

import numpy as np
import pandas as pd
import pytest

from crowd_data import league as LG
from crowd_data import league_judge as JG
from crowd_data.config import load_config

BASE = load_config()


def _cfg(**over):
    cfg = copy.deepcopy(BASE)
    cfg["league"]["enabled"] = True
    cfg["league"]["bootstrap"] = {"reps": 300, "seed": 1}
    cfg["league"]["min_n"] = 20
    cfg["league"]["stability"]["min_month_rows"] = 30
    cfg["league"].update(over)
    return cfg


# ---------------- stability and within-ticker ----------------
def _size_preds(mode="steady", seed=1, tickers=("A", "B", "C", "D"), months=10):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-01-02", periods=21 * months)
    rows = []
    for k, t in enumerate(tickers):
        rate = 0.15 + 0.2 * k                                     # each ticker has its own usual rate of big moves
        sig = rng.normal(size=len(dates))                         # a day-to-day driver the engine can see
        pbig = np.clip(rate + (0.25 * np.tanh(sig) if mode != "names" else 0.0), 0.02, 0.98)
        big = (rng.random(len(dates)) < pbig).astype(float)
        base = np.full(len(dates), 0.4)
        if mode == "names":
            boost = np.full(len(dates), rate)                     # knows the NAME only, no timing at all
        else:
            boost = np.clip(rate + 0.25 * np.tanh(sig), 0.02, 0.98)
            if mode == "one_stretch":
                boost = np.where(dates.month == 3, boost, base)   # informative in one month only
        dumb = np.clip(0.4 + 0.02 * rng.normal(size=len(dates)), 0.02, 0.98)
        rows.append(pd.DataFrame({"ticker": t, "date": dates, "y": big * 3.0, "abs_y": big * 3.0, "big": big, "p_base_rate": base, "p_boost": boost, "p_dumb_vol": dumb}))
    return pd.concat(rows, ignore_index=True)


def test_stability_steady_edge_is_stable_and_one_stretch_is_flagged():
    steady = LG.stability(_size_preds("steady"), _cfg())
    assert steady["verdict"] == "STABLE" and steady["share"] >= BASE["league"]["stability"]["min_month_share"]
    one = LG.stability(_size_preds("one_stretch"), _cfg())
    assert one["verdict"] == "ONE STRETCH" and len(one["carry_months"]) >= 1
    assert {"month", "n", "skill_boost", "skill_dumb", "diff"} <= set(steady["months"][0])


def test_stability_skips_months_with_too_few_rows():
    p = _size_preds("steady")
    cfg = _cfg()
    cfg["league"]["stability"]["min_month_rows"] = 10**6
    assert LG.stability(p, cfg)["verdict"] == "UNDECIDED"


def test_within_ticker_finds_timing_when_the_engine_sees_day_to_day_moves():
    w = LG.within_ticker(_size_preds("steady"), _cfg())
    by = {r["engine"]: r for r in w["table"]}
    assert by["boost"]["within_skill"] > 0 and w["verdict"] == "TIMING" and w["boost_minus_dumb_lo"] > 0


def test_within_ticker_calls_out_name_picking_only():
    w = LG.within_ticker(_size_preds("names"), _cfg())
    by = {r["engine"]: r for r in w["table"]}
    assert by["boost"]["overall_skill"] > 0                       # it looks good overall ...
    assert w["verdict"] == "NAME-PICKING ONLY"                    # ... but only because it knows which names are jumpy
    assert by["boost"]["within_skill"] < by["boost"]["overall_skill"]


def test_counted_is_context_not_ranked_in_the_size_report():
    rng = np.random.default_rng(3)
    p = _size_preds("steady")
    p["p_counted"], p["abstain_counted"] = 0.4, True
    res = {"task": "size", "table": [{"engine": "boost", "rank": 1, "verdict": "GREEN", "brier_skill": 0.1, "skill_ci90": [0.0, 0.2], "adds_over_bench": True, "auc": 0.6,
                                         "top_hit_share": 0.5, "base_share": 0.4, "coverage": 1.0, "ece": 0.05},
                                        {"engine": "counted", "rank": 2, "verdict": "RED", "brier_skill": -0.0, "skill_ci90": [0.0, 0.0], "adds_over_bench": False, "auc": 0.5,
                                         "top_hit_share": 0.4, "base_share": 0.4, "coverage": 0.03, "ece": 0.1}],
           "alpha_each": 0.01, "window": ["2026-01-02", "2026-12-03"], "tickers": 4, "n_rows": 10, "big_share": 0.4, "sniper": None,
           "context_engines": ["counted"]}
    md = LG.report_md(res)
    ranked = md.split("## Context")[0]
    assert "| counted |" not in ranked and "context" in md.lower() and "| 1 | boost |" in md


# ---------------- options judge ----------------
def _chain(ticker="AAA", spots=None, days=None, iv=0.5, spread=0.10, with_underlying=True, expiries=None):
    """Synthetic real-looking chain: weekly expiries, 1-dollar strikes, mid = intrinsic + a time value, bid/ask = mid -/+ spread/2."""
    days = pd.DatetimeIndex(days)
    expiries = pd.DatetimeIndex(expiries if expiries is not None else pd.date_range(days[0] + pd.Timedelta(days=3), periods=10, freq="7D"))
    rows = []
    for d, s in zip(days, spots):
        for e in expiries:
            dte = (e - d).days
            if dte < 0:
                continue
            for k in np.arange(math.floor(s) - 10, math.floor(s) + 11):
                tv = max(0.05, 0.4 * iv * s * math.sqrt(max(dte, 1) / 365) * math.exp(-abs(k - s) / 8))
                for tp in ("C", "P"):
                    intr = max(s - k, 0) if tp == "C" else max(k - s, 0)
                    mid = intr + tv
                    rows.append({"date": d, "ticker": ticker, "expiry": e, "strike": float(k), "type": tp, "bid": round(mid - spread / 2, 4), "ask": round(mid + spread / 2, 4),
                                 "underlying_close": s if with_underlying else np.nan, "iv": iv})
    return pd.DataFrame(rows)


def _days(n=14):
    return pd.bdate_range("2026-03-02", periods=n)


def test_min_dte_comes_from_the_trader_config_not_a_copied_number():
    cfg = _cfg()
    T = cfg["paper_desk"]["trader"]
    assert JG.min_dte(cfg) == math.ceil(T["reaction_sessions"] * 7 / 5) + T["expiry_buffer_days"]


def test_strangle_picks_the_legs_the_prereg_says_and_prices_real_bid_ask_with_costs():
    cfg = _cfg()
    days = _days()
    spots = [100.4] + [100.4] * 13
    ch = _chain(days=days, spots=spots)
    entry = ch[ch["date"] == days[0]]
    ex = ch[ch["date"] == days[5]]
    tr = JG.strangle_trade(entry, ex, cfg)
    assert tr["ok"] and tr["call_strike"] == 101.0 and tr["put_strike"] == 100.0                # nearest strike strictly above / below spot
    assert (tr["expiry"] - days[0]).days >= JG.min_dte(cfg)
    T = cfg["paper_desk"]["trader"]
    c = entry[(entry["expiry"] == tr["expiry"]) & (entry["strike"] == 101.0) & (entry["type"] == "C")].iloc[0]
    p = entry[(entry["expiry"] == tr["expiry"]) & (entry["strike"] == 100.0) & (entry["type"] == "P")].iloc[0]
    sf, m, com = T["slippage_spread_fraction"], T["contract_multiplier"], T["commission_per_contract"]
    expect_in = sum((r["ask"] + sf * (r["ask"] - r["bid"])) * m + com for r in (c, p))
    assert tr["entry_cost"] == pytest.approx(expect_in)
    assert tr["net"] == pytest.approx(tr["proceeds"] - tr["entry_cost"]) and tr["ret"] == pytest.approx(tr["net"] / tr["entry_cost"])


def test_big_move_makes_money_and_no_move_loses_to_costs():
    cfg = _cfg()
    days = _days()
    big = _chain(days=days, spots=[100.4] * 1 + [100.4, 103, 108, 112, 118] + [118] * 8)
    quiet = _chain(days=days, spots=[100.4] * 14)
    h = cfg["league"]["horizon"]
    b = JG.strangle_trade(big[big["date"] == days[0]], big[big["date"] == days[h]], cfg)
    q = JG.strangle_trade(quiet[quiet["date"] == days[0]], quiet[quiet["date"] == days[h]], cfg)
    assert b["ret"] > 0 and q["ret"] < 0


def test_missing_ask_missing_exit_quotes_are_not_scored_never_filled_in():
    cfg = _cfg()
    days = _days()
    ch = _chain(days=days, spots=[100.4] * 14)
    entry = ch[ch["date"] == days[0]].copy()
    ex = ch[ch["date"] == days[5]]
    e2 = entry.copy()
    e2.loc[(e2["type"] == "C") & (e2["strike"] == 101.0), "ask"] = np.nan
    t1 = JG.strangle_trade(e2, ex, cfg)
    assert not t1["ok"] and "ask" in t1["reason"]
    t2 = JG.strangle_trade(entry, ex.iloc[0:0], cfg)
    assert not t2["ok"] and "exit" in t2["reason"]
    t3 = JG.strangle_trade(entry.iloc[0:0], ex, cfg)
    assert not t3["ok"]


def test_zero_exit_bid_is_valued_at_intrinsic():
    cfg = _cfg()
    days = _days()
    ch = _chain(days=days, spots=[100.4] * 5 + [112] * 9)
    entry = ch[ch["date"] == days[0]]
    ex = ch[ch["date"] == days[5]].copy()
    ex["bid"] = np.nan                                              # no bid at all: the call must still be worth its intrinsic value
    tr = JG.strangle_trade(entry, ex, cfg)
    assert tr["ok"] and tr["proceeds"] > 0
    m = cfg["paper_desk"]["trader"]["contract_multiplier"]
    assert tr["proceeds"] == pytest.approx((112 - tr["call_strike"]) * m - 2 * cfg["paper_desk"]["trader"]["commission_per_contract"])


def test_spot_falls_back_to_put_call_parity_when_underlying_close_is_missing():
    cfg = _cfg()
    days = _days()
    a = _chain(days=days, spots=[100.4] * 14, with_underlying=True)
    b = _chain(days=days, spots=[100.4] * 14, with_underlying=False)
    ta = JG.strangle_trade(a[a["date"] == days[0]], a[a["date"] == days[5]], cfg)
    tb = JG.strangle_trade(b[b["date"] == days[0]], b[b["date"] == days[5]], cfg)
    assert (ta["call_strike"], ta["put_strike"]) == (tb["call_strike"], tb["put_strike"])


def _sel_frame():
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2026-03-02", periods=6)
    rows = []
    for d in days:
        for k in range(20):
            rows.append({"ticker": f"T{k:02d}", "date": d, "p_boost": rng.random(), "p_dumb_vol": rng.random(), "iv_pct": rng.random(), "iv_missing": float(k == 3)})
    return pd.DataFrame(rows)


def test_selection_is_the_top_share_of_each_days_cross_section_and_iv_cheap_adds_a_filter():
    cfg = _cfg()
    f = JG.select_flags(_sel_frame(), cfg)
    k = math.ceil(cfg["league"]["judge"]["top_frac"] * 20)
    assert (f.groupby("date")["sel_boost_top"].sum() == k).all() and (f.groupby("date")["sel_dumb_top"].sum() == k).all()
    cheap = f[f["sel_boost_top_iv_cheap"]]
    assert (cheap["iv_pct"] <= cfg["league"]["judge"]["iv_cap"]).all() and (cheap["iv_missing"] == 0).all()
    assert f["sel_boost_top_iv_cheap"].sum() <= f["sel_boost_top"].sum()


def test_selection_on_a_day_ignores_every_other_day():
    cfg = _cfg()
    f = _sel_frame()
    a = JG.select_flags(f, cfg)
    g = f.copy()
    later = g["date"] > g["date"].min()
    g.loc[later, "p_boost"] = 1 - g.loc[later, "p_boost"]           # rewrite every later day
    b = JG.select_flags(g, cfg)
    day0 = f["date"].min()
    pd.testing.assert_series_equal(a[a["date"] == day0]["sel_boost_top"].reset_index(drop=True), b[b["date"] == day0]["sel_boost_top"].reset_index(drop=True))


def _trades(boost_mean=0.5, other_mean=-0.1, n_dates=60, n_per=20, k=2, seed=0, klass="real", worst_delta=0.0, best_delta=0.0, dumb_mean=None):
    """n_per tickers per date. Boost picks k names, dumb_vol picks k other names. Returns the schema score_judge reads."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-01-05", periods=n_dates)
    rows = []
    for d in dates:
        names = rng.permutation(n_per)
        boost, dumb = set(names[:k]), set(names[k:2 * k])
        for j in range(n_per):
            m = boost_mean if j in boost else (other_mean if dumb_mean is None else (dumb_mean if j in dumb else other_mean))
            r = m + rng.normal(scale=0.3)
            rows.append({"ticker": f"T{j:02d}", "date": d, "ok": True, "entry_ok": True, "reason": "", "klass": klass, "entry_cost": 100.0, "cost_share": 0.05,
                         "ret_point": r, "ret_worst": r + worst_delta, "ret_best": r + best_delta, "net_point": r * 100, "net_worst": (r + worst_delta) * 100, "net_best": (r + best_delta) * 100,
                         "sel_boost_top": j in boost, "sel_dumb_top": j in dumb, "sel_boost_top_iv_cheap": False})
    return pd.DataFrame(rows)


def test_judge_passes_only_when_boost_makes_money_and_beats_dumb_picks_on_the_same_dates():
    res = JG.score_judge(_trades(boost_mean=0.5, other_mean=-0.1, n_dates=120), _cfg())
    r = res["table"][0]
    assert r["verdict"] == "JUDGE PASSES" and r["mean_point"] > 0 and r["h2h_point_lo"] > 0 and r["h2h_worst"] > 0
    assert r["h2h_point_dates"] == 120 and "mean_not_selected_point" in r


def test_boost_that_only_ties_the_dumb_picks_is_not_a_pass():
    res = JG.score_judge(_trades(boost_mean=0.3, other_mean=0.3, n_dates=120), _cfg())
    assert res["table"][0]["verdict"] == "PROMISING, NOT PROVEN"


def test_empty_after_costs_needs_even_the_best_bound_to_lose_and_ends_linking():
    res = JG.score_judge(_trades(boost_mean=-0.2, other_mean=-0.2, n_dates=120), _cfg())
    assert res["table"][0]["verdict"] == "EMPTY AFTER COSTS"
    assert "stop linking" in JG.report_md({**res, "universe": ["A"], "gap_tickers": [], "tickers": 1}).lower()
    saved = JG.score_judge(_trades(boost_mean=-0.2, other_mean=-0.2, n_dates=120, best_delta=0.4), _cfg())     # a generous best case that earns money: not empty
    assert saved["table"][0]["verdict"] != "EMPTY AFTER COSTS"


def test_low_coverage_or_too_few_strangles_is_not_answered_never_a_verdict():
    res = JG.score_judge(_trades(klass="intrinsic", n_dates=120), _cfg())
    assert res["table"][0]["verdict"] == "NOT ANSWERED" and res["table"][0]["coverage"] < BASE["league"]["judge"]["min_coverage"]
    res2 = JG.score_judge(_trades(n_dates=120), _cfg(min_n=10**6))
    assert res2["table"][0]["verdict"] == "NOT ANSWERED"


def test_every_class_is_reported_and_worthless_ones_are_never_dropped():
    t = pd.concat([_trades(klass="real", n_dates=40, seed=1), _trades(klass="intrinsic", n_dates=40, seed=2).assign(date=lambda d: d["date"] + pd.Timedelta(days=400))], ignore_index=True)
    r = JG.score_judge(t, _cfg())["table"][0]
    assert r["classes"]["intrinsic"] > 0 and r["classes"]["real"] > 0 and r["class_mean_point"]["intrinsic"] is not None
    assert r["n_selected"] == r["classes"]["real"] + r["classes"]["carried"] + r["classes"]["intrinsic"]


def test_alpha_is_split_over_the_variants():
    res = JG.score_judge(_trades(n_dates=60), _cfg())
    assert res["alpha_each"] == pytest.approx(BASE["league"]["alpha"] / len(BASE["league"]["judge"]["variants"]))


def test_report_shows_bounds_coverage_universe_gap_and_costs():
    res = JG.score_judge(_trades(n_dates=60), _cfg())
    md = JG.report_md({**res, "universe": ["A", "B"], "gap_tickers": ["X", "Y", "Z"], "tickers": 5}).lower()
    for word in ("strangle", "no trade", "after costs", "bid", "worst", "point", "best", "coverage", "gap", "measurement only", "dumb-volatility"):
        assert word in md, word


# ---- Amendment 4: exit bounds from a carried-forward quote ----
def _carry_setup(exit_spot=100.4, carried_bid_factor=1.0):
    cfg = _cfg()
    days = _days(14)
    h = cfg["league"]["horizon"]
    ch = _chain(days=days, spots=[100.4] * 14)
    entry = ch[ch["date"] == days[0]]
    tr0 = JG.strangle_trade(entry, ch[ch["date"] == days[h]], cfg)
    E, ck, pk = tr0["expiry"], tr0["call_strike"], tr0["put_strike"]
    exit_chain = ch[ch["date"] == days[h]]
    gone = exit_chain[~((exit_chain["expiry"] == E))]                  # the bought expiry is not listed on the exit day (the real-data gap)
    window = [ch[ch["date"] == days[h - 1]].copy()]
    window[0].loc[window[0]["expiry"] == E, "bid"] *= carried_bid_factor
    return cfg, entry, gone, window, (E, ck, pk)


def test_carried_bid_gives_worst_le_point_le_best_and_real_bid_makes_them_equal():
    cfg, entry, gone, window, _ = _carry_setup()
    tr = JG.strangle_trade(entry, gone, cfg, window)
    assert tr["ok"] and tr["klass"] == "carried"
    assert tr["ret_worst"] <= tr["ret_point"] <= tr["ret_best"] and tr["ret_worst"] < tr["ret_best"]
    days = _days(14)
    ch = _chain(days=days, spots=[100.4] * 14)
    real = JG.strangle_trade(ch[ch["date"] == days[0]], ch[ch["date"] == days[5]], cfg, window)
    assert real["klass"] == "real" and real["ret_worst"] == pytest.approx(real["ret_point"]) == pytest.approx(real["ret_best"])


def test_intrinsic_is_the_floor_when_the_carried_bid_is_below_it():
    cfg, entry, gone, window, (E, ck, pk) = _carry_setup(carried_bid_factor=0.001)       # a stale, tiny carried bid
    g = gone.copy()
    g["underlying_close"] = 112.0                                                           # the stock ran: the call is now deep in the money
    tr = JG.strangle_trade(entry, g, cfg, window)
    m = cfg["paper_desk"]["trader"]["contract_multiplier"]
    com = cfg["paper_desk"]["trader"]["commission_per_contract"]
    call_floor = (112.0 - ck) * m
    assert tr["proceeds_point"] >= call_floor - 2 * com - 1e-6 and tr["proceeds_worst"] == pytest.approx(call_floor - 2 * com)


def test_no_carry_available_is_an_intrinsic_class_strangle_still_scored():
    cfg, entry, gone, _, _ = _carry_setup()
    tr = JG.strangle_trade(entry, gone, cfg, [])
    assert tr["ok"] and tr["klass"] == "intrinsic" and tr["ret_worst"] == pytest.approx(tr["ret_point"]) == pytest.approx(tr["ret_best"])


def test_universe_is_tickers_priceable_at_entry_on_enough_sessions_from_quotes_only():
    cfg = _cfg()
    rows = []
    for t, share in (("GOOD", 0.9), ("EDGE", 0.5), ("THIN", 0.2)):
        for i in range(100):
            rows.append({"ticker": t, "date": pd.Timestamp("2026-01-05") + pd.Timedelta(days=i), "entry_ok": i < share * 100})
    assert JG.judge_universe(pd.DataFrame(rows), cfg) == ["EDGE", "GOOD"]


def test_run_judge_end_to_end_on_a_synthetic_chain_and_refuses_when_dial_off():
    cfg = _cfg()
    days = _days(14)
    tickers = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH", "III", "JJJ"]
    chains = {t: _chain(ticker=t, days=days, spots=[100.4] * 5 + [112 if i % 2 else 100.4 for i in range(9)]) for t in tickers}
    rows, trows = [], []
    for k, t in enumerate(tickers):
        for d in days[:7]:
            rows.append({"ticker": t, "date": d, "y": 0.0, "abs_y": 0.0, "big": 0.0, "p_base_rate": 0.4, "p_boost": 0.1 * k, "p_dumb_vol": 0.5 - 0.05 * k})
            trows.append({"ticker": t, "date": d, "iv_pct": 0.3, "iv_missing": 0.0})
    for d in days:
        for t in tickers:
            if d not in days[:7]:
                trows.append({"ticker": t, "date": d, "iv_pct": 0.3, "iv_missing": 0.0, "y": np.nan})
    table = pd.DataFrame(trows)
    preds = pd.DataFrame(rows)
    res = JG.run_judge(preds, table, cfg, lambda t: chains[t], require_enabled=True)
    assert res["n_signal_days"] == 7 and res["trades_priced"] > 0 and "table" in res
    cfg["league"]["enabled"] = False
    with pytest.raises(PermissionError):
        JG.run_judge(preds, table, cfg, lambda t: chains[t], require_enabled=True)


# ---------------- exit-quote diagnosis (read-only, step 4) ----------------
def _diag_setup():
    cfg = _cfg()
    days = _days(14)
    tickers = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    chains = {t: _chain(ticker=t, days=days, spots=[100.4] * 14) for t in tickers}
    h = cfg["league"]["horizon"]
    exit_day = days[h]
    # BBB: nothing at all on the exit day (ticker-day absent)
    chains["BBB"] = chains["BBB"][chains["BBB"]["date"] != exit_day]
    # CCC: the entry expiry is not listed on the exit day
    entry = chains["CCC"][chains["CCC"]["date"] == days[0]]
    E = entry["expiry"][(entry["expiry"] - days[0]).dt.days >= JG.min_dte(cfg)].min()
    chains["CCC"] = chains["CCC"][~((chains["CCC"]["date"] == exit_day) & (chains["CCC"]["expiry"] == E))]
    # DDD: expiry listed but both strikes missing
    s = chains["DDD"]
    chains["DDD"] = s[~((s["date"] == exit_day) & (s["expiry"] == E) & (s["strike"].isin([100.0, 101.0])))]
    # EEE: strikes listed, bid null
    s = chains["EEE"].copy()
    s.loc[(s["date"] == exit_day) & (s["expiry"] == E), "bid"] = np.nan
    chains["EEE"] = s
    trades = pd.DataFrame([{"ticker": t, "date": days[0], "ok": True, "reason": ""} for t in tickers])
    return cfg, days, chains, trades


def test_diagnose_sorts_every_missing_exit_quote_into_its_cause():
    cfg, days, chains, trades = _diag_setup()
    d = JG.diagnose(trades, lambda t: chains[t], np.array(days), cfg)
    ex = d["exit_causes"]
    assert ex["real bid"] == 2                                   # AAA both legs
    assert ex["exit chain missing for the ticker-day"] == 2      # BBB
    assert ex["expiry not listed on the exit day"] == 2          # CCC
    assert ex["strike not listed (expiry is)"] == 2              # DDD
    assert ex["listed but bid missing or zero"] == 2             # EEE
    assert d["trades"]["both_legs_real"] == 1 and d["trades"]["no_leg_real"] == 4


def test_diagnose_counts_carry_forward_availability_and_entry_failures():
    cfg, days, chains, trades = _diag_setup()
    trades = pd.concat([trades, pd.DataFrame([{"ticker": "ZZZ", "date": days[0], "ok": False, "reason": "no entry chain"},
                                                {"ticker": "ZZZ", "date": days[1], "ok": False, "reason": "no entry chain"}])], ignore_index=True)
    chains["ZZZ"] = pd.DataFrame(columns=chains["AAA"].columns)
    d = JG.diagnose(trades, lambda t: chains[t], np.array(days), cfg)
    assert d["entry_reasons"]["no entry chain"] == 2
    assert d["tickers_never_priceable"] == ["ZZZ"]
    assert d["carry_forward"]["available_both"] >= 1              # BBB / CCC / DDD / EEE still had a real bid within the carry window
    assert d["carry_forward"]["window_sessions"] == cfg["league"]["judge"]["diagnose_carry_sessions"]


def test_diagnose_report_names_each_cause_in_plain_words():
    cfg, days, chains, trades = _diag_setup()
    md = JG.diagnose_md(JG.diagnose(trades, lambda t: chains[t], np.array(days), cfg)).lower()
    assert "exit chain missing" in md and "expiry not listed" in md and "carry" in md and "measurement only" in md
