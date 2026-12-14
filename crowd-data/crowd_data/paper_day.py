"""The daily paper desk run (C7), in order: snapshot -> settle -> grade skipped days -> trade -> govern. Every step logs to the ledger.
Today's model rows come from a cells file the existing pipeline writes on the PC (config paper_desk.day.cells_file)."""
from __future__ import annotations

import pandas as pd

from . import chain_snapshot as CS
from . import paper_governor as GV
from . import paper_models as PM
from . import paper_trader as PT


def atm_iv(ledger, ticker: str, day: str, S: dict):
    """Average IV of the call and put nearest the money on the shortest expiry that covers event + reaction, from today's snapshot. None if absent."""
    snap = ledger.latest_snapshot(ticker, day)
    if snap is None or snap[1] != day or not snap[2]:
        return None
    q = pd.read_sql_query("SELECT expiry, strike, iv FROM chain_quotes WHERE snapshot_id=? AND iv IS NOT NULL", ledger.raw, params=(snap[0],))
    if q.empty:
        return None
    need = int(-(-S["reaction_sessions"] * 7 // 5)) + int(S["expiry_buffer_days"])
    q["dte"] = (pd.to_datetime(q["expiry"]) - pd.Timestamp(day)).dt.days
    q = q[q["dte"] >= need]
    if q.empty:
        return None
    q = q[q["dte"] == q["dte"].min()]
    near = q.iloc[(q["strike"] - snap[2]).abs().argsort()[:2]]
    return float(near["iv"].mean())


def fresh_rows(cells: pd.DataFrame, day: str, cfg: dict) -> pd.DataFrame:
    """Per name: a ticker whose newest cells row is older than max_cells_age_days is left out (some names lag the others)."""
    age = (pd.Timestamp(day) - pd.to_datetime(cells["date"]).dt.normalize()).dt.days
    return cells[age <= cfg["paper_desk"]["day"]["max_cells_age_days"]]


def rows_for_model(cells: pd.DataFrame, model, ledger, day: str, cfg: dict) -> pd.DataFrame:
    S, D = PT.T(cfg), cfg["paper_desk"]["day"]
    if "date" in cells:
        cells = fresh_rows(cells, day, cfg).reset_index(drop=True)
    out = []
    p = model.predict(cells) if len(cells) else []
    for t, pu, mv in zip(cells["ticker"], p, cells.get(D["expected_move_column"], pd.Series([None] * len(cells)))):
        out.append({"ticker": t, "p_up": float(pu), "expected_move_pct": None if pd.isna(mv) else float(mv), "iv": atm_iv(ledger, t, day, S)})
    return pd.DataFrame(out, columns=["ticker", "p_up", "expected_move_pct", "iv"])


def cells_stale(cells: pd.DataFrame, now, cfg: dict) -> bool:
    """True when there are no cells or the newest row is older than max_cells_age_days: a stale table must never drive a trade."""
    if cells is None or cells.empty or "date" not in cells:
        return True
    age = (pd.Timestamp(now).tz_localize(None).normalize() - pd.to_datetime(cells["date"]).max().normalize()).days
    return age > cfg["paper_desk"]["day"]["max_cells_age_days"]


def run_day(ledger, cfg: dict, cells: pd.DataFrame, models: dict, fetcher, now, sleep=None) -> dict:
    """models = {model_id: SeedModel}. Returns a summary. Retired models trade nothing (only active seats do)."""
    S = PT.T(cfg)
    day = pd.Timestamp(now).strftime("%Y-%m-%d")
    kw = {"sleep": sleep} if sleep else {}
    snap = CS.run_snapshot(CS.snapshot_tickers(cfg), fetcher, ledger, cfg["paper_desk"]["chain"], now=now, **kw)
    seats = ledger.seats()
    active = [m for m in seats[seats["status"] == "active"]["model_id"] if m in models]
    closed = {m: PT.settle_open(ledger, m, now, S) for m in active}
    graded = {m: PT.grade_no_trades(ledger, m, now, S) for m in active}
    stale = cells_stale(cells, now, cfg)
    empty = pd.DataFrame(columns=["ticker", "p_up", "expected_move_pct", "iv"])
    cards = {m: PT.run_day(ledger, m, empty if stale else rows_for_model(cells, models[m], ledger, day, cfg), now, S) for m in active}
    return {"snapshot": snap, "closed": closed, "graded": graded, "cards": cards, "stale_cells": stale, "governor": GV.govern(ledger, cfg, now)}
