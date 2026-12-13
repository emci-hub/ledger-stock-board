"""Bankroll, bust, seats, promotion, rollback (paper desk C5, Constitution rules 7 and 8). Everything is automatic and everything is logged:
no human dial, no silent flip. State is always the newest event row in the append-only ledger.
- Bust: equity below bust_equity_fraction of the start bankroll -> the model is retired; the next challenger takes the live seat and ITS bankroll
  resets to the start amount (only the new model's).
- Promotion: a shadow takes the live seat only after promote_min_closed_trades closed paper trades AND promote_min_weeks, beating the live model's
  realized P&L after costs over the same window AND better calibration (Brier) on its graded predictions. The seat swap, evidence and time are logged.
- Rollback: after a promotion, once the new live model has rollback_min_closed_trades closed trades since, if its P&L since promotion is below the
  model it replaced (which keeps paper trading as a shadow), the old model gets the seat back. Logged."""
from __future__ import annotations

import json

import pandas as pd

from . import paper_models as PM
from . import paper_trader as PT


def G(cfg: dict) -> dict:
    return cfg["paper_desk"]["governor"]


def live_model(ledger):
    s = ledger.seats()
    r = s[(s["seat"] == "live") & (s["status"] == "active")]
    return None if r.empty else str(r.sort_values("id").iloc[-1]["model_id"])


def shadows(ledger) -> list[str]:
    s = ledger.seats()
    return [str(m) for m in s[(s["seat"] == "shadow") & (s["status"] == "active")].sort_values("id")["model_id"]]


def pnl(ledger, model_id: str, since=None) -> tuple[float, int]:
    """Realized P&L after costs of trades CLOSED on/after `since` (buy + sell bankroll rows of each closed trade) and how many closed."""
    q = ("SELECT o.trade_id, o.closed_at FROM trade_outcomes o JOIN paper_trades t ON t.id=o.trade_id WHERE t.model_id=?" + (" AND o.closed_at>=?" if since is not None else ""))
    rows = ledger.raw.execute(q, (model_id,) + ((pd.Timestamp(since).isoformat(),) if since is not None else ())).fetchall()
    if not rows:
        return 0.0, 0
    ids = [r[0] for r in rows]
    total = ledger.raw.execute(f"SELECT COALESCE(SUM(amount),0) FROM bankroll_events WHERE trade_id IN ({','.join('?' * len(ids))})", ids).fetchone()[0]
    return float(total), len(ids)


def first_trade_at(ledger, model_id: str):
    r = ledger.raw.execute("SELECT MIN(logged_at) FROM paper_trades WHERE model_id=?", (model_id,)).fetchone()[0]
    return None if r is None else pd.Timestamp(r)


def graded_predictions(ledger, model_id: str, S: dict) -> pd.DataFrame:
    """(p_up, up) for every prediction with a known outcome: trades (entry snapshot spot vs spot grade_after_sessions later) and graded NO TRADE calls."""
    out = []
    for tid, tick, snap_id, p in ledger.raw.execute("SELECT id, ticker, snapshot_id, p_up FROM paper_trades WHERE model_id=? AND p_up IS NOT NULL AND snapshot_id IS NOT NULL", (model_id,)):
        a = ledger.raw.execute("SELECT day, spot FROM chain_snapshots WHERE id=?", (snap_id,)).fetchone()
        target = (pd.Timestamp(a[0]) + pd.tseries.offsets.BDay(S["grade_after_sessions"])).strftime("%Y-%m-%d")
        b = ledger.spot_on_or_after(tick, target)
        if a[1] and b and b[1] and b[0] >= target:
            out.append((p, int(b[1] > a[1])))
    for reasons, move in ledger.raw.execute("SELECT c.reasons, g.actual_move_pct FROM no_trade_grades g JOIN no_trade_calls c ON c.id=g.call_id WHERE c.model_id=?", (model_id,)):
        p = json.loads(reasons).get("p_up")
        if p is not None:
            out.append((p, int(move > 0)))
    return pd.DataFrame(out, columns=["p_up", "up"])


def equity(ledger, model_id: str, S: dict) -> float:
    return PT.open_equity(ledger, model_id, S)


def retire_if_bust(ledger, model_id: str, now, S: dict, Gs: dict) -> bool:
    if not ledger.has_bankroll(model_id):
        return False
    if equity(ledger, model_id, S) < Gs["bust_equity_fraction"] * S["start_bankroll"]:
        ledger.add_seat(seat="retired", model_id=model_id, status="retired", at=now, note=f"bust: equity {equity(ledger, model_id, S):.2f}")
        return True
    return False


def _swap_in(ledger, new_id: str, now, S: dict, note: str, reset: bool):
    ledger.add_seat(seat="live", model_id=new_id, status="active", at=now, note=note)
    if reset and ledger.has_bankroll(new_id):
        ledger.add_bankroll(model_id=new_id, at=now, kind="reset", amount=S["start_bankroll"] - equity(ledger, new_id, S), note="bankroll reset for the new live model")


def govern(ledger, cfg: dict, now) -> list[str]:
    """One pass, run daily after settling. Returns the events it logged (also in the ledger)."""
    S, Gs = PT.T(cfg), G(cfg)
    log = []
    live = live_model(ledger)
    # 1. bust: retire any active model that busted; if it held the live seat, the next challenger takes it and only its bankroll resets
    for m in [x for x in ([live] if live else []) + shadows(ledger)]:
        if retire_if_bust(ledger, m, now, S, Gs):
            log.append(f"retired {m}")
            if m == live:
                nxt = next(iter(shadows(ledger)), None)
                if nxt:
                    _swap_in(ledger, nxt, now, S, f"takes the live seat after {m} bust", reset=True)
                    ledger.raw.execute("INSERT INTO promotions (at, kind, model_id, from_model_id, evidence) VALUES (?,?,?,?,?)",
                                       (pd.Timestamp(now).isoformat(), "bust_replacement", nxt, m, json.dumps({"bust": m})))
                    ledger.raw.commit()
                    log.append(f"{nxt} took the live seat")
                    live = nxt
                else:
                    live = None
    live = live_model(ledger)
    if live is None:
        return log
    # 2. rollback check for the newest promotion
    last = ledger.raw.execute("SELECT id, at, kind, model_id, from_model_id FROM promotions WHERE kind='promotion' ORDER BY id DESC LIMIT 1").fetchone()
    rolled = ledger.raw.execute("SELECT 1 FROM promotions WHERE kind='rollback' AND id>?", (last[0],)).fetchone() if last else None
    if last and not rolled and last[3] == live and last[4] and last[4] in shadows(ledger):
        new_p, n_new = pnl(ledger, live, since=last[1])
        if n_new >= Gs["rollback_min_closed_trades"]:
            old_p, _ = pnl(ledger, last[4], since=last[1])
            if new_p < old_p:
                ev = {"new": live, "new_pnl": new_p, "old": last[4], "old_pnl": old_p, "closed_since": n_new}
                ledger.add_seat(seat="shadow", model_id=live, status="active", at=now, note="rolled back")
                ledger.add_seat(seat="live", model_id=last[4], status="active", at=now, note="rollback: previous model did better since the promotion")
                ledger.raw.execute("INSERT INTO promotions (at, kind, model_id, from_model_id, evidence) VALUES (?,?,?,?,?)", (pd.Timestamp(now).isoformat(), "rollback", last[4], live, json.dumps(ev)))
                ledger.raw.commit()
                log.append(f"rollback: {last[4]} back on the live seat")
                return log
    # 3. promotion: the first shadow (queue order) that clears every bar
    for ch in shadows(ledger):
        ev = promotion_evidence(ledger, ch, live, now, S, Gs, cfg)
        if ev["ok"]:
            ledger.add_seat(seat="shadow", model_id=live, status="active", at=now, note=f"replaced by {ch}")
            _swap_in(ledger, ch, now, S, f"promoted over {live}", reset=False)
            ledger.raw.execute("INSERT INTO promotions (at, kind, model_id, from_model_id, evidence) VALUES (?,?,?,?,?)", (pd.Timestamp(now).isoformat(), "promotion", ch, live, json.dumps(ev)))
            ledger.raw.commit()
            log.append(f"promoted {ch} over {live}")
            break
    return log


def promotion_evidence(ledger, ch: str, live: str, now, S: dict, Gs: dict, cfg: dict) -> dict:
    ev = {"ok": False, "challenger": ch, "live": live}
    start = first_trade_at(ledger, ch)
    ch_p, n = pnl(ledger, ch)
    ev.update(closed_trades=n, challenger_pnl=ch_p)
    if start is None or n < Gs["promote_min_closed_trades"]:
        ev["why"] = "not enough closed trades"
        return ev
    weeks = (pd.Timestamp(now) - start).days / 7
    ev["weeks"] = weeks
    if weeks < Gs["promote_min_weeks"]:
        ev["why"] = "not enough weeks"
        return ev
    live_p, _ = pnl(ledger, live, since=start)
    ev["live_pnl_same_window"] = live_p
    if not ch_p > live_p:
        ev["why"] = "does not beat live P&L after costs"
        return ev
    a, b = graded_predictions(ledger, ch, S), graded_predictions(ledger, live, S)
    if len(a) < Gs["min_graded_for_calibration"] or len(b) < Gs["min_graded_for_calibration"]:
        ev["why"] = "not enough graded predictions for calibration"
        return ev
    bins = PM.settings(cfg)["calibration_bins"]
    ca, cb = PM.calibration(a["p_up"], a["up"], bins), PM.calibration(b["p_up"], b["up"], bins)
    ev.update(challenger_brier=ca["brier"], live_brier=cb["brier"])
    if not ca["brier"] < cb["brier"]:
        ev["why"] = "calibration is not better than live"
        return ev
    ev["ok"] = True
    return ev
