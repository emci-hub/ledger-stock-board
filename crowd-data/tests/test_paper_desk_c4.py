"""Paper desk C4: decision, contract, sizing, costs, sell-on-double, expiry, NO TRADE grading. Numbers read from config."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from crowd_data import paper_trader as PT
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

S = PT.T(load_config())
DAY0 = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)


def _iv_for_implied(target_pct):          # invert implied_5d_pct so tests do not copy a number
    return target_pct / (100 * (S["reaction_sessions"] / 252) ** 0.5 * 0.8)


def test_decide_follows_probability_and_needs_the_edge():
    iv = _iv_for_implied(5.0)
    big = 5.0 * S["edge_margin"] + 1
    assert PT.decide(S["p_call"] + 0.01, big, iv, S)[0] == "CALL"
    assert PT.decide(S["p_put"] - 0.01, big, iv, S)[0] == "PUT"
    assert PT.decide(0.5, big, iv, S)[0] == "NO TRADE"                 # inside the band
    assert PT.decide(S["p_call"] + 0.1, 5.0, iv, S)[0] == "NO TRADE"   # counted move does not beat the implied move


def test_missing_input_is_no_trade_with_a_reason_never_a_default():
    for args in [(None, 9.0, 0.5), (0.7, None, 0.5), (0.7, 9.0, None), (float("nan"), 9.0, 0.5)]:
        call, why = PT.decide(*args, S)
        assert call == "NO TRADE" and why


def _quotes():
    return pd.DataFrame([
        dict(expiry="2026-12-18", type="C", strike=100.0, bid=1.0, ask=1.1),    # too short: does not cover event + reaction
        dict(expiry="2027-01-15", type="C", strike=100.0, bid=4.0, ask=4.2),
        dict(expiry="2027-01-15", type="C", strike=110.0, bid=1.0, ask=1.2),
        dict(expiry="2027-02-19", type="C", strike=100.0, bid=6.0, ask=6.3),
        dict(expiry="2027-01-15", type="P", strike=100.0, bid=3.0, ask=3.2)])


def test_contract_is_shortest_covering_expiry_nearest_strike():
    c = PT.pick_contract(_quotes(), "CALL", 101.0, "2026-12-14", S)
    assert str(c.expiry) == "2027-01-15" and c.strike == 100.0
    assert PT.pick_contract(_quotes(), "PUT", 101.0, "2026-12-14", S).type == "P"
    assert PT.pick_contract(_quotes().iloc[:1], "CALL", 100.0, "2026-12-14", S) is None


def test_costs_always_and_size_respects_cash():
    c = PT.entry_cost(4.0, 4.2, S)
    assert c > S["commission_per_contract"]
    n = PT.size(0.9, "CALL", 4.2, 4.0, cash=10000, equity=10000, S=S)
    assert 1 <= n * (4.2 * S["contract_multiplier"] + c) <= S["max_fraction"] * 10000
    assert PT.size(0.9, "CALL", 4.2, 4.0, cash=10, equity=10000, S=S) == 0


def _seed_snapshot(L, day, spot, quotes, ticker="NVDA"):
    t = datetime.fromisoformat(f"{day}T21:00:00+00:00")
    sid = L.add_snapshot(ticker=ticker, taken_at=t, source="yahoo", spot=spot, n_raw=len(quotes), n_kept=len(quotes), drops={})
    L.add_quotes(sid, quotes.assign(iv=0.5, open_interest=100.0, volume=10.0))
    return sid


def _day(L, now, p_up=0.9, move=30.0):
    rows = pd.DataFrame([dict(ticker="NVDA", p_up=p_up, expected_move_pct=move, iv=_iv_for_implied(5.0))])
    return PT.run_day(L, "m1", rows, now, S)


def test_trade_logged_with_bankroll_debit_then_sold_on_double(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    _seed_snapshot(L, "2026-12-14", 101.0, _quotes())
    card = _day(L, DAY0)
    assert card[0]["call"] == "CALL" and card[0]["strike"] == 100.0 and card[0]["contracts"] >= 1
    assert L.cash("m1") < S["start_bankroll"] and len(L.open_trades("m1")) == 1
    # a later day: the same contract's bid reaches 2x entry ask
    later = datetime(2026, 12, 18, 21, 0, tzinfo=timezone.utc)
    dq = _quotes().copy(); dq.loc[(dq.type == "C") & (dq.strike == 100.0) & (dq.expiry == "2027-01-15"), ["bid", "ask"]] = [4.2 * S["double_at"] + 0.1, 8.7]
    _seed_snapshot(L, "2026-12-18", 120.0, dq)
    assert PT.settle_open(L, "m1", later, S) == [card[0]["trade_id"]]
    assert len(L.open_trades("m1")) == 0
    assert L.raw.execute("SELECT reason FROM trade_outcomes").fetchone()[0] == "double"
    assert L.cash("m1") > S["start_bankroll"]            # a double beats the costs


def test_expiry_pays_intrinsic_and_untouched_contract_stays_open(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    _seed_snapshot(L, "2026-12-14", 101.0, _quotes())
    _day(L, DAY0)
    mid = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)
    _seed_snapshot(L, "2026-12-21", 101.0, _quotes().iloc[:1])      # our contract has no quote today
    assert PT.settle_open(L, "m1", mid, S) == []                     # not expired, no quote: stays open, never guessed
    end = datetime(2027, 1, 15, 21, 0, tzinfo=timezone.utc)
    _seed_snapshot(L, "2027-01-15", 90.0, _quotes().iloc[:1])
    assert len(PT.settle_open(L, "m1", end, S)) == 1
    assert L.raw.execute("SELECT exit_price, reason FROM trade_outcomes").fetchone() == (0.0, "expiry")     # call 100 with spot 90 = worthless


def test_no_trade_is_logged_and_graded_against_the_actual_move(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    _seed_snapshot(L, "2026-12-14", 100.0, _quotes())
    _day(L, DAY0, p_up=0.5)                                           # NO TRADE (inside the band)
    assert L.count("no_trade_calls") == 1 and L.count("paper_trades") == 0
    assert PT.grade_no_trades(L, "m1", DAY0, S) == 0                  # too early
    _seed_snapshot(L, "2026-12-21", 130.0, _quotes())                 # +30% is bigger than the implied 5% x margin
    assert PT.grade_no_trades(L, "m1", datetime(2026, 12, 22, tzinfo=timezone.utc), S) == 1
    v, mv = L.raw.execute("SELECT verdict, actual_move_pct FROM no_trade_grades").fetchone()
    assert v == "missed" and abs(mv - 30.0) < 1e-6


def test_no_snapshot_today_means_no_trade(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    card = _day(L, DAY0)
    assert card[0]["call"] == "NO TRADE" and "no snapshot today" in card[0]["why"]
