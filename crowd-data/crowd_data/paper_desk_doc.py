"""The paper desk page document (C6): today's trade card + the scoreboard per model, built ONLY from the ledger. Display numbers are
computed here on the PC, never on the site. A model with no closed trades shows win rate and P&L as null ("unavailable"), never zero."""
from __future__ import annotations

import json

import pandas as pd

from . import paper_governor as GV
from . import paper_models as PM
from . import paper_trader as PT

SCHEMA = "crowd-signal-paperdesk/1"


def _card(ledger, model_id: str, seat: str, day: str, S: dict) -> list[dict]:
    out = []
    for t in ledger.raw.execute("SELECT id, ticker, side, strike, expiry, entry_ask, contracts, costs, exit_rule, p_up FROM paper_trades WHERE model_id=? AND substr(logged_at,1,10)=? ORDER BY id", (model_id, day)):
        out.append({"model_id": model_id, "seat": seat, "ticker": t[1], "call": t[2], "strike": t[3], "expiry": t[4], "entry": t[5],
                    "exit": f"sell when the bid reaches {S['double_at'] * t[5]:.2f} (x{S['double_at']:g}), else hold to expiry", "contracts": t[6], "costs": t[7], "p_up": t[9]})
    for c in ledger.raw.execute("SELECT ticker, reasons FROM no_trade_calls WHERE model_id=? AND day=? ORDER BY id", (model_id, day)):
        r = json.loads(c[1])
        out.append({"model_id": model_id, "seat": seat, "ticker": c[0], "call": "NO TRADE", "why": r.get("why") or [], "p_up": r.get("p_up")})
    return out


def _board_row(ledger, model_id: str, seat: str, status: str, cfg: dict) -> dict:
    S = PT.T(cfg)
    p, n = GV.pnl(ledger, model_id)
    wins = ledger.raw.execute("SELECT COUNT(*) FROM (SELECT trade_id, SUM(amount) a FROM bankroll_events WHERE trade_id IS NOT NULL AND model_id=? "
                              "AND trade_id IN (SELECT trade_id FROM trade_outcomes) GROUP BY trade_id) WHERE a>0", (model_id,)).fetchone()[0]
    g = GV.graded_predictions(ledger, model_id, S)
    cal = PM.calibration(g["p_up"], g["up"], PM.settings(cfg)["calibration_bins"])
    ntg = ledger.raw.execute("SELECT COUNT(*), SUM(g.verdict='missed') FROM no_trade_grades g JOIN no_trade_calls c ON c.id=g.call_id WHERE c.model_id=?", (model_id,)).fetchone()
    return {"model_id": model_id, "seat": seat, "status": status, "closed_trades": n, "open_trades": int(len(ledger.open_trades(model_id))),
            "pnl": p if n else None, "win_rate": (wins / n) if n else None,
            "cash": ledger.cash(model_id) if ledger.has_bankroll(model_id) else None,
            "equity": PT.open_equity(ledger, model_id, S) if ledger.has_bankroll(model_id) else None,
            "brier": cal["brier"], "graded_predictions": cal["n"], "calibration_bins": cal["bins"],
            "no_trade_graded": int(ntg[0] or 0), "no_trade_missed": int(ntg[1] or 0) if ntg[0] else None}


def build(ledger, cfg: dict, as_of: str) -> dict:
    S = PT.T(cfg)
    seats = ledger.seats()
    board, card = [], []
    for r in seats.sort_values("id").itertuples():
        board.append(_board_row(ledger, r.model_id, r.seat, r.status, cfg))
        if r.status == "active":
            card.extend(_card(ledger, r.model_id, r.seat, as_of, S))
    promos = [dict(zip(("at", "kind", "model_id", "from_model_id"), x)) for x in ledger.raw.execute("SELECT at, kind, model_id, from_model_id FROM promotions ORDER BY id DESC LIMIT 20")]
    return {"schema": SCHEMA, "paper_only": True, "as_of": as_of, "card": card, "scoreboard": board, "promotions": promos,
            "rules": {"start_bankroll": S["start_bankroll"], "promote_min_closed_trades": GV.G(cfg)["promote_min_closed_trades"],
                      "promote_min_weeks": GV.G(cfg)["promote_min_weeks"]}}
