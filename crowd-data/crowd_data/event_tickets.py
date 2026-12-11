"""Event tickets: the counted odds of an event set against the options price, PAPER ONLY, NO TRADE scored (emci 2026-12-11).
A ticket is CALL / PUT only when (1) the pooled cell earned odds from earlier events (n >= min_n_odds, current reader only),
(2) the band excludes 50%, (3) option IV exists on Day 0 and the cell's counted median 5-day move beats the IV-implied 5-day
move by `edge_margin`. Everything else is NO TRADE with the reasons. A ticket is written once (append-only ledger) from cells
built ONLY from events whose 5-day outcome closed before that Day 0: no look-ahead. Outcomes fill in when the 5 days close.
A CALL/PUT carries the exit rule (sell when the option doubles) and the shortest expiry that covers the event plus the 5-session
reaction (min_expiry_days). The option price path is not stored for new events, so "did it double" is graded as unavailable, never guessed.
The old Crowd Signal model stays the /signals default until these tickets pass a pre-registered luck bar (dial replace_default)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import event_objects as EO

COLS = ["accession", "ticker", "day0", "era", "pool", "tier", "call", "reasons", "implied_5d_pct", "cell_n", "p_up", "median_move",
        "realized_5d_pct", "direction_hit", "beat_implied", "status", "made_at", "min_expiry_days", "exit_rule"]


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["event_tickets"]


def implied_5d(iv0) -> float:
    """Straddle-style 5-session expected absolute move from annualised ATM IV (decimal, or percent if > 3)."""
    if iv0 is None or not np.isfinite(iv0) or iv0 <= 0:
        return np.nan
    iv = iv0 / 100.0 if iv0 > 3 else iv0
    return float(iv * np.sqrt(5 / 252) * 100 * 0.8)          # 0.8 = ATM straddle ~ 0.8 x sigma x sqrt(t)


def min_expiry_days(cfg: dict) -> int:
    """The option must outlive the event AND the reaction window: reaction sessions in calendar days plus a buffer."""
    S = settings(cfg)
    return int(np.ceil(S["reaction_sessions"] * 7 / 5)) + int(S["expiry_buffer_days"])


def decide(ev: pd.Series, cell: pd.Series | None, cfg: dict) -> tuple[str, list[str]]:
    S = settings(cfg)
    why = []
    if cell is None or not bool(cell.get("earns_odds")):
        why.append("cell has too few earlier cases for odds")
    else:
        if cell["band_lo"] <= 0.5 <= cell["band_hi"]:
            why.append("odds band includes 50%")
    imp = implied_5d(ev.get("iv0"))
    if not np.isfinite(imp):
        why.append("no option IV on Day 0")
    elif cell is not None and pd.notna(cell.get("median_move")) and abs(cell["median_move"]) < imp * (1 + S["edge_margin"]):
        why.append("counted median move does not beat the implied move")
    if str(ev["tier"]) == "watch":
        why.append("WATCH is the soft list, never a ticket")
    if why:
        return "NO TRADE", why
    return ("CALL" if cell["p_up"] > 0.5 else "PUT"), ["cell odds, band and implied move all pass"]


def update(cfg: dict, root: Path, objs: pd.DataFrame, now: str) -> pd.DataFrame:
    S = settings(cfg)
    p = root / "store" / "driver_lab" / "events" / "event_tickets.parquet"
    led = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=COLS)
    for c in COLS:                       # older ledger files lack newer columns: add them empty (unknown), never invent values
        if c not in led.columns:
            led[c] = None
    have = set(led["accession"])
    start = pd.Timestamp(S["ticket_start"])
    rows = []
    for _, ev in objs[(pd.to_datetime(objs["day0"]) >= start) & (objs["tier"] != "watch")].sort_values("day0").iterrows():
        if ev["accession"] in have:
            continue
        prior = objs[(pd.to_datetime(objs["day0"]) + pd.Timedelta(days=10)) < ev["day0"]]       # closed outcomes only
        cells = EO.cells(prior, cfg)
        c = cells[(cells["pool"] == ev["pool"]) & (cells["tier"] == ev["tier"]) & (cells["era"] == ev["era"])]
        call, why = decide(ev, c.iloc[0] if len(c) else None, cfg)
        rows.append({"accession": ev["accession"], "ticker": ev["ticker"], "day0": ev["day0"], "era": ev["era"], "pool": ev["pool"],
                     "tier": ev["tier"], "call": call, "reasons": "; ".join(why), "implied_5d_pct": implied_5d(ev.get("iv0")),
                     "cell_n": int(c.iloc[0]["with_outcome"]) if len(c) else 0, "p_up": c.iloc[0].get("p_up") if len(c) else np.nan,
                     "median_move": c.iloc[0].get("median_move") if len(c) else np.nan, "realized_5d_pct": np.nan,
                     "direction_hit": None, "beat_implied": None, "status": "open", "made_at": now,
                     "min_expiry_days": min_expiry_days(cfg), "exit_rule": S["exit_rule"]})
    if rows:
        led = pd.concat([led, pd.DataFrame(rows)], ignore_index=True) if len(led) else pd.DataFrame(rows)
    fwd = dict(zip(objs["accession"], objs["fwd_1_5"]))
    for i, r in led.iterrows():
        if r["status"] == "open" and pd.notna(fwd.get(r["accession"], np.nan)):
            real = float(fwd[r["accession"]])
            led.at[i, "realized_5d_pct"] = real
            led.at[i, "status"] = "closed"
            if r["call"] in ("CALL", "PUT"):
                led.at[i, "direction_hit"] = bool((real > 0) == (r["call"] == "CALL"))
            if pd.notna(r["implied_5d_pct"]):
                led.at[i, "beat_implied"] = bool(abs(real) > r["implied_5d_pct"])
    p.parent.mkdir(parents=True, exist_ok=True)
    led.to_parquet(p, index=False)
    return led


def score(led: pd.DataFrame) -> dict:
    """Paper track record. NO TRADE is scored too: how often the stock really moved more than the options priced (a missed
    move) and how often not (a saved loss)."""
    closed = led[led["status"] == "closed"]
    nt = closed[closed["call"] == "NO TRADE"]
    tr = closed[closed["call"].isin(["CALL", "PUT"])]
    known = nt["beat_implied"].dropna()
    return {"tickets": int(len(led)), "open": int((led["status"] == "open").sum()), "closed": int(len(closed)),
            "no_trade_closed": int(len(nt)), "no_trade_stock_moved_more_than_implied": int(known.sum()) if len(known) else None,
            "no_trade_with_implied_known": int(len(known)), "calls_puts_closed": int(len(tr)),
            "direction_hits": int(tr["direction_hit"].dropna().sum()) if len(tr) else 0}
