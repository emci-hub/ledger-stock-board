"""Close open tickets from real quotes (PROJECT_CONTEXT 4b state 2). Same rules as the labels:
entry the first trading day after the signal at the ask + fee, marks at the bid - fee, +100% target,
stop, time-out at half the days to expiry. A ticket only closes once its exit is actually known.
Shadow trades close the same way. NO TRADE tickets close with what the stock did next."""
from __future__ import annotations

import pandas as pd

from ..labels import label_one
from .specialists import SPECIALISTS
from .ticket import now_iso


def close_ticket(t: dict, opts: pd.DataFrame, stock: pd.DataFrame, as_of, cfg: dict) -> dict | None:
    as_of = pd.Timestamp(as_of)
    sig = pd.Timestamp(t["signal_date"])
    if t["call"] == "NO TRADE":
        bucket = getattr(SPECIALISTS.get(t["specialist"]), "bucket", None)
        horizon = sig + pd.Timedelta(days=cfg["labels"]["buckets"][bucket]["max_dte"] if bucket else
                                     max(b["max_dte"] for b in cfg["labels"]["buckets"].values()))
        if as_of < horizon:
            return None
        s = stock.assign(date=pd.to_datetime(stock["date"])).set_index("date")["adj_close"]
        after = s[(s.index > sig) & (s.index <= horizon)]
        base = s.get(sig)
        move = round(float(after.iloc[-1] / base - 1) * 100, 2) if len(after) and base else None
        return {"id": t["id"], "status": "closed", "closed_at": now_iso(),
                "outcome": {"result": "no_trade", "underlying_move_pct": move, "through": str(horizon.date())}}
    c = t["contract"]
    o = opts.assign(date=pd.to_datetime(opts["date"]), expiry=pd.to_datetime(opts["expiry"]))
    path = o[(o["expiry"] == pd.Timestamp(c["expiry"])) & (o["strike"] == c["strike"]) & (o["type"] == c["type"])]
    path = path[path["date"] > sig].sort_values("date")
    days = sorted(o.loc[o["date"] > sig, "date"].unique())
    if not days:
        return None
    entry_day = pd.Timestamp(days[0])
    if entry_day > as_of:
        return None
    first = path[path["date"] == entry_day]
    if first.empty or not (first["ask"].iloc[0] > 0):
        return {"id": t["id"], "status": "closed", "closed_at": now_iso(),
                "outcome": {"result": "no_entry_quote", "entry_date": str(entry_day.date()), "return_pct": None}}
    e = first.iloc[0]
    dte = (pd.Timestamp(c["expiry"]) - entry_day).days
    entry = pd.Series({"date": entry_day, "ask": e["ask"], "dte": dte})
    lab = label_one(path[(path["date"] > entry_day) & (path["date"] <= as_of)], entry, cfg)
    timeout = entry_day + pd.Timedelta(days=int(dte * cfg["labels"]["timeout_fraction_of_dte"]))
    done = lab["outcome"] in ("target", "stop") or (lab["outcome"] in ("timeout", "no_exit_data") and as_of >= timeout)
    if not done:
        return None
    ret = (lab["exit_value"] / lab["entry_cost"] - 1) * 100 if pd.notna(lab["exit_value"]) else None
    return {"id": t["id"], "status": "closed", "closed_at": now_iso(),
            "outcome": {"result": lab["outcome"], "entry_date": str(entry_day.date()),
                        "entry_cost": round(float(lab["entry_cost"]), 4),
                        "exit_date": None if pd.isna(lab["exit_date"]) else str(pd.Timestamp(lab["exit_date"]).date()),
                        "exit_value": None if pd.isna(lab["exit_value"]) else round(float(lab["exit_value"]), 4),
                        "return_pct": None if ret is None else round(float(ret), 2),
                        "max_multiple_so_far": None if pd.isna(lab["max_multiple_if_held"]) else round(float(lab["max_multiple_if_held"]), 3)}}
