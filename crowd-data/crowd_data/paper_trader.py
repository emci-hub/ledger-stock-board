"""Paper trader (paper desk C4). CALL / PUT / NO TRADE from a model's P(up) and the counted-vs-implied move, a real bid/ask contract from
today's ledger snapshot, sizing from the model's own bankroll, costs always (commission + share of the spread, both ways), sell-on-double,
expiry covering event + reaction. Every trade is written to the ledger BEFORE its outcome exists. Missing input = NO TRADE with the reason
(never a default). PAPER ONLY: nothing here talks to a broker."""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd


def T(cfg: dict) -> dict:
    return cfg["paper_desk"]["trader"]


def implied_5d_pct(iv, S: dict) -> float | None:
    """ATM straddle-style expected absolute move over the reaction window, percent (same arithmetic as event_tickets.implied_5d)."""
    if iv is None or pd.isna(iv) or iv <= 0:
        return None
    return float(iv * math.sqrt(S["reaction_sessions"] / 252) * 100 * 0.8)


def decide(p_up, expected_move_pct, iv, S: dict) -> tuple[str, list[str]]:
    """Returns ('CALL'|'PUT'|'NO TRADE', reasons). The counted expected move must beat the implied move by edge_margin."""
    why = []
    if p_up is None or pd.isna(p_up):
        why.append("no model probability")
    impl = implied_5d_pct(iv, S)
    if impl is None:
        why.append("no option implied move")
    if expected_move_pct is None or pd.isna(expected_move_pct):
        why.append("no counted expected move")
    if why:
        return "NO TRADE", why
    if abs(expected_move_pct) < impl * S["edge_margin"]:
        return "NO TRADE", [f"expected move {abs(expected_move_pct):.1f}% does not beat implied {impl:.1f}% x {S['edge_margin']}"]
    if p_up >= S["p_call"]:
        return "CALL", []
    if p_up <= S["p_put"]:
        return "PUT", []
    return "NO TRADE", [f"P(up) {p_up:.2f} inside the no-trade band {S['p_put']}-{S['p_call']}"]


def pick_contract(quotes: pd.DataFrame, side: str, spot: float, today, S: dict):
    """Shortest expiry that covers event + reaction, strike nearest the target. Quotes are already liquidity-filtered (C1). None if none."""
    need = int(math.ceil(S["reaction_sessions"] * 7 / 5)) + int(S["expiry_buffer_days"])
    q = quotes[quotes["type"] == side[0]].copy()
    q["dte"] = (pd.to_datetime(q["expiry"]) - pd.Timestamp(today)).dt.days
    q = q[q["dte"] >= need]
    if q.empty:
        return None
    q = q[q["dte"] == q["dte"].min()]
    target = spot * (1 + (1 if side == "CALL" else -1) * S["strike_otm_pct"] / 100)
    return q.iloc[(q["strike"] - target).abs().argsort().iloc[0]]


def entry_cost(bid: float, ask: float, S: dict) -> float:
    """Per contract, one way: commission + share of the spread as slippage."""
    return S["commission_per_contract"] + S["slippage_spread_fraction"] * (ask - bid) * S["contract_multiplier"]


def size(p_up: float, side: str, ask: float, bid: float, cash: float, equity: float, S: dict) -> int:
    """Contracts from conviction: base_fraction at the threshold, growing with distance past it, capped. 0 if it cannot be afforded."""
    thr = S["p_call"] if side == "CALL" else S["p_put"]
    reach = abs(p_up - 0.5) / max(abs(thr - 0.5), 1e-9)
    frac = min(S["max_fraction"], S["base_fraction"] * reach)
    per = ask * S["contract_multiplier"] + entry_cost(bid, ask, S)
    budget = min(frac * equity, cash)
    return int(budget // per)


def open_equity(ledger, model_id: str, S: dict) -> float:
    """Cash plus what open trades cost at entry (a conservative equity: no marking up, no guessing a price)."""
    ot = ledger.open_trades(model_id)
    held = float((ot["entry_ask"] * ot["contracts"] * S["contract_multiplier"]).sum()) if len(ot) else 0.0
    return ledger.cash(model_id) + held


def run_day(ledger, model_id: str, rows: pd.DataFrame, now, S: dict) -> list[dict]:
    """rows: one line per ticker with ticker, p_up, expected_move_pct, iv. Writes trades / NO TRADE calls. Returns the day's trade card lines."""
    day = pd.Timestamp(now).strftime("%Y-%m-%d")
    if not ledger.has_bankroll(model_id):
        ledger.add_bankroll(model_id=model_id, at=now, kind="start", amount=S["start_bankroll"], note="bankroll for this model")
    card = []
    for r in rows.itertuples():
        call, why = decide(r.p_up, r.expected_move_pct, r.iv, S)
        snap = ledger.latest_snapshot(r.ticker, day)
        contract = None
        if call != "NO TRADE":
            if snap is None or snap[1] != day or snap[2] is None:
                call, why = "NO TRADE", ["no snapshot today"]
            else:
                qs = pd.read_sql_query("SELECT * FROM chain_quotes WHERE snapshot_id=?", ledger.raw, params=(snap[0],))
                contract = pick_contract(qs, call, snap[2], day, S)
                if contract is None:
                    call, why = "NO TRADE", ["no liquid contract that covers event + reaction"]
        if call != "NO TRADE":
            ot = ledger.open_trades(model_id)
            if len(ot) >= S["max_open_per_model"]:
                call, why = "NO TRADE", ["max open trades"]
            elif ((ot["ticker"] == r.ticker).any() if len(ot) else False):
                call, why = "NO TRADE", ["already open in this ticker"]
        if call != "NO TRADE":
            n = size(r.p_up, call, contract.ask, contract.bid, ledger.cash(model_id), open_equity(ledger, model_id, S), S)
            if n < 1:
                call, why = "NO TRADE", ["cannot afford one contract inside the bankroll"]
        if call == "NO TRADE":
            ledger.add_no_trade(model_id=model_id, ticker=r.ticker, day=day, logged_at=now,
                                reasons={"why": why, "p_up": None if pd.isna(r.p_up) else float(r.p_up), "implied_5d_pct": implied_5d_pct(r.iv, S), "expected_move_pct": None if pd.isna(r.expected_move_pct) else float(r.expected_move_pct)})
            card.append({"ticker": r.ticker, "call": "NO TRADE", "why": why})
            continue
        costs = entry_cost(contract.bid, contract.ask, S) * n
        tid = ledger.add_trade(model_id=model_id, ticker=r.ticker, side=call, strike=float(contract.strike), expiry=contract.expiry, entry_bid=float(contract.bid),
                               entry_ask=float(contract.ask), contracts=int(n), costs=float(costs), logged_at=now, snapshot_id=snap[0],
                               exit_rule=f"sell when bid >= {S['double_at']}x entry ask, else at expiry", why=f"P(up) {r.p_up:.2f}", p_up=float(r.p_up))
        ledger.add_bankroll(model_id=model_id, at=now, kind="buy", amount=-(contract.ask * S["contract_multiplier"] * n + costs), note=f"trade {tid}", trade_id=tid)
        card.append({"ticker": r.ticker, "call": call, "strike": float(contract.strike), "expiry": str(contract.expiry)[:10], "entry": float(contract.ask),
                     "exit": f"sell at {S['double_at'] * contract.ask:.2f} (bid) or hold to expiry", "contracts": int(n), "trade_id": tid})
    return card


def settle_open(ledger, model_id: str, now, S: dict) -> list[int]:
    """Close what is due: sell-on-double when today's real bid reaches the target; at expiry for intrinsic value from the last known spot.
    A trade whose contract has no quote today and has not expired stays open. Costs on exit. Returns closed trade ids."""
    day = pd.Timestamp(now).strftime("%Y-%m-%d")
    closed = []
    for t in ledger.open_trades(model_id).itertuples():
        exit_price = reason = None
        exit_slip = 0.0
        snap = ledger.latest_snapshot(t.ticker, day)
        if str(t.expiry) <= day:
            if snap is not None and snap[2] is not None:
                spot = snap[2]
                exit_price = max(spot - t.strike, 0.0) if t.side == "CALL" else max(t.strike - spot, 0.0)
                reason = "expiry"
        elif snap is not None and snap[1] == day:
            q = ledger.raw.execute("SELECT bid, ask FROM chain_quotes WHERE snapshot_id=? AND type=? AND strike=? AND expiry=?", (snap[0], t.side[0], t.strike, str(t.expiry)[:10])).fetchone()
            if q is not None and q[0] >= S["double_at"] * t.entry_ask:
                exit_price, reason, exit_slip = float(q[0]), "double", S["slippage_spread_fraction"] * (q[1] - q[0]) * S["contract_multiplier"] * t.contracts
        if exit_price is None:
            continue
        ledger.add_outcome(trade_id=t.id, closed_at=now, exit_price=float(exit_price), reason=reason)
        exit_cost = S["commission_per_contract"] * t.contracts + exit_slip       # costs always: commission both ways, spread share when we sell a live quote
        ledger.add_bankroll(model_id=model_id, at=now, kind="sell", amount=exit_price * S["contract_multiplier"] * t.contracts - exit_cost, note=f"trade {t.id} {reason}", trade_id=int(t.id))
        closed.append(int(t.id))
    return closed


def grade_no_trades(ledger, model_id: str, now, S: dict) -> int:
    """Grade each NO TRADE call against the actual move grade_after_sessions later, from our own snapshot spots. verdict: missed (the move beat the
    implied move x edge_margin: an option would have paid) or correct. Needs both spots; otherwise stays ungraded (never guessed)."""
    n = 0
    rows = ledger.raw.execute("SELECT c.id, c.ticker, c.day, c.reasons FROM no_trade_calls c LEFT JOIN no_trade_grades g ON g.call_id=c.id WHERE g.id IS NULL AND c.model_id=?", (model_id,)).fetchall()
    for cid, ticker, day, reasons in rows:
        target = (pd.Timestamp(day) + pd.tseries.offsets.BDay(S["grade_after_sessions"])).strftime("%Y-%m-%d")
        if target > pd.Timestamp(now).strftime("%Y-%m-%d"):
            continue
        a, b = ledger.spot_on_or_after(ticker, day), ledger.spot_on_or_after(ticker, target)
        if a is None or b is None or a[1] in (None, 0):
            continue
        move = (b[1] / a[1] - 1) * 100
        impl = json.loads(reasons).get("implied_5d_pct")
        verdict = "missed" if impl is not None and abs(move) >= impl * S["edge_margin"] else "correct"
        ledger.add_no_trade_grade(call_id=cid, graded_at=now, actual_move_pct=float(move), verdict=verdict)
        n += 1
    return n
