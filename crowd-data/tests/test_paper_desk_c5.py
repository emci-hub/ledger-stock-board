"""Paper desk C5: bust, replacement, promotion bars, rollback. All thresholds read from config."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pandas as pd

from crowd_data import paper_governor as GV
from crowd_data import paper_trader as PT
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

CFG = load_config()
S, Gs = PT.T(CFG), GV.G(CFG)
T0 = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)


def _desk(tmp_path, models=("live", "chal")):
    L = Ledger(tmp_path / "l.sqlite")
    L.add_seat(seat="live", model_id=models[0], status="active", at=T0)
    for m in models[1:]:
        L.add_seat(seat="shadow", model_id=m, status="active", at=T0)
    for m in models:
        L.add_bankroll(model_id=m, at=T0, kind="start", amount=S["start_bankroll"])
    return L


def _closed_trade(L, model, when, profit, p_up=0.7, snap=None):
    tid = L.add_trade(model_id=model, ticker="NVDA", side="CALL", strike=100.0, expiry="2027-03-19", entry_bid=1.0, entry_ask=1.0, contracts=1, costs=0.0,
                      logged_at=when, snapshot_id=snap, p_up=p_up)
    L.add_bankroll(model_id=model, at=when, kind="buy", amount=-100.0, note="x", trade_id=tid)
    L.add_outcome(trade_id=tid, closed_at=when + timedelta(days=1), exit_price=1.0 + profit / 100, reason="double" if profit > 0 else "expiry")
    L.add_bankroll(model_id=model, at=when + timedelta(days=1), kind="sell", amount=100.0 + profit, note="x", trade_id=tid)
    return tid


def test_bust_retires_live_and_next_challenger_takes_seat_with_only_its_bankroll_reset(tmp_path):
    L = _desk(tmp_path)
    L.add_bankroll(model_id="live", at=T0, kind="buy", amount=-S["start_bankroll"] * (1 - Gs["bust_equity_fraction"] / 2), note="loss")
    L.add_bankroll(model_id="chal", at=T0, kind="buy", amount=-1500.0, note="loss")        # challenger down, not bust
    log = GV.govern(L, CFG, T0 + timedelta(days=1))
    assert "retired live" in log[0] and GV.live_model(L) == "chal"
    assert L.cash("chal") == S["start_bankroll"]            # reset for the new model only
    assert L.cash("live") < S["start_bankroll"] * Gs["bust_equity_fraction"]       # the retired one is not touched
    assert L.raw.execute("SELECT kind FROM promotions").fetchone()[0] == "bust_replacement"


def _fill(L, model, n, profit, start):
    for i in range(n):
        _closed_trade(L, model, start + timedelta(days=i % 20), profit)


def test_no_promotion_before_both_trade_count_and_weeks(tmp_path):
    L = _desk(tmp_path)
    _fill(L, "chal", Gs["promote_min_closed_trades"] - 1, 50.0, T0)
    assert GV.govern(L, CFG, T0 + timedelta(weeks=Gs["promote_min_weeks"] + 1)) == []
    _fill(L, "chal", 1, 50.0, T0)
    assert GV.govern(L, CFG, T0 + timedelta(days=5)) == []           # enough trades but too young
    assert GV.live_model(L) == "live"


def test_promotion_needs_pnl_and_calibration_then_swaps_and_logs(tmp_path):
    L = _desk(tmp_path)
    n = max(Gs["promote_min_closed_trades"], Gs["min_graded_for_calibration"])
    _fill(L, "chal", n, 50.0, T0)
    later = T0 + timedelta(weeks=Gs["promote_min_weeks"] + 1)
    # P&L is better, but with no graded predictions calibration cannot be judged -> no promotion
    assert GV.govern(L, CFG, later) == []
    # graded predictions: challenger confident and right, live confident and wrong
    for i in range(n):
        for m, p, up_after in (("chal", 0.9, 1), ("live", 0.9, 0)):
            sid = L.add_snapshot(ticker=f"T{i}{m}", taken_at=T0, source="y", spot=100.0, n_raw=0, n_kept=0, drops={})
            L.add_trade(model_id=m, ticker=f"T{i}{m}", side="CALL", strike=1, expiry="2027-03-19", entry_bid=1, entry_ask=1, contracts=1, costs=0, logged_at=T0, snapshot_id=sid, p_up=p)
            tgt = (T0 + pd.tseries.offsets.BDay(S["grade_after_sessions"])).strftime("%Y-%m-%d")
            L.add_snapshot(ticker=f"T{i}{m}", taken_at=datetime.fromisoformat(tgt + "T21:00:00+00:00"), source="y", spot=110.0 if up_after else 90.0, n_raw=0, n_kept=0, drops={})
    log = GV.govern(L, CFG, later)
    assert log == ["promoted chal over live"] and GV.live_model(L) == "chal" and "live" in GV.shadows(L)
    ev = json.loads(L.raw.execute("SELECT evidence FROM promotions WHERE kind='promotion'").fetchone()[0])
    assert ev["ok"] and ev["challenger_brier"] < ev["live_brier"]


def test_rollback_when_the_replaced_model_does_better_since_the_promotion(tmp_path):
    L = _desk(tmp_path)
    promo = T0 + timedelta(days=40)
    L.add_seat(seat="shadow", model_id="live", status="active", at=promo)
    L.add_seat(seat="live", model_id="chal", status="active", at=promo)
    L.raw.execute("INSERT INTO promotions (at, kind, model_id, from_model_id, evidence) VALUES (?,?,?,?,?)", (promo.isoformat(), "promotion", "chal", "live", "{}"))
    L.raw.commit()
    _fill(L, "chal", Gs["rollback_min_closed_trades"], -20.0, promo + timedelta(days=1))
    _fill(L, "live", 3, 80.0, promo + timedelta(days=1))
    log = GV.govern(L, CFG, promo + timedelta(days=60))
    assert log == ["rollback: live back on the live seat"] and GV.live_model(L) == "live"
    assert L.raw.execute("SELECT COUNT(*) FROM promotions WHERE kind='rollback'").fetchone()[0] == 1


def test_no_rollback_if_the_new_model_is_doing_better(tmp_path):
    L = _desk(tmp_path)
    promo = T0 + timedelta(days=40)
    L.add_seat(seat="shadow", model_id="live", status="active", at=promo)
    L.add_seat(seat="live", model_id="chal", status="active", at=promo)
    L.raw.execute("INSERT INTO promotions (at, kind, model_id, from_model_id, evidence) VALUES (?,?,?,?,?)", (promo.isoformat(), "promotion", "chal", "live", "{}"))
    L.raw.commit()
    _fill(L, "chal", Gs["rollback_min_closed_trades"], 30.0, promo + timedelta(days=1))
    assert GV.govern(L, CFG, promo + timedelta(days=60)) == [] and GV.live_model(L) == "chal"
