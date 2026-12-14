"""Valuation + live put/call (paper desk C2). Pure functions; no hard-coded numbers (limits in config paper_desk.valuation).
Trailing 12 months are built from what was PUBLIC on the day (filed <= day): quarters from 10-Q facts, Q4 = fiscal year - Q1..Q3.
Fewer than four quarters, or a non-positive denominator, gives None = "unavailable". Never a default number."""
from __future__ import annotations

import time

import pandas as pd


def _days(f) -> int:
    return (pd.Timestamp(f["end"]) - pd.Timestamp(f["start"])).days


def ttm(facts: list[dict], day, S: dict):
    """facts: XBRL rows {start, end, val, filed, form, fp}. Returns trailing-12-month total as of `day`, or None."""
    day = pd.Timestamp(day)
    pub = [f for f in facts if f.get("start") and pd.Timestamp(f["filed"]) <= day]
    qlo, qhi = S["quarter_days"]
    ylo, yhi = S["year_days"]
    quarters: dict[pd.Timestamp, float] = {}
    for f in pub:
        if qlo <= _days(f) <= qhi:
            quarters[pd.Timestamp(f["end"])] = float(f["val"])
    for f in pub:                                   # fiscal year -> its fourth quarter, only if the other three are known
        if ylo <= _days(f) <= yhi:
            end = pd.Timestamp(f["end"])
            start = pd.Timestamp(f["start"])
            inside = [e for e in quarters if start < e < end - pd.Timedelta(days=qlo // 2)]
            if len(inside) == 3 and end not in quarters:
                quarters[end] = float(f["val"]) - sum(quarters[e] for e in inside)
    ends = sorted(quarters)[-4:]
    if len(ends) < 4:
        return None
    return float(sum(quarters[e] for e in ends))


def ratio(numerator, denominator):
    """P/S or P/E. None when either side is missing or the denominator is not positive."""
    if numerator is None or denominator is None or pd.isna(numerator) or pd.isna(denominator) or denominator <= 0:
        return None
    return float(numerator) / float(denominator)


def fetch_concept(cik: int, concept: str, get_json, S: dict, sleep=time.sleep) -> list[dict]:
    """One SEC companyconcept call (small JSON). Caller supplies get_json(url) with the declared SEC User-Agent; we pace it."""
    sleep(1.0 / S["max_per_second"])
    d = get_json(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{int(cik):010d}/us-gaap/{concept}.json")
    out = []
    for unit_rows in (d.get("units") or {}).values():
        for r in unit_rows:
            out.append(dict(start=r.get("start"), end=r.get("end"), val=r.get("val"), filed=r.get("filed"), form=r.get("form"), fp=r.get("fp")))
    return out


def live_put_call(ledger) -> pd.DataFrame:
    """Put/call volume ratio per ticker per snapshot day from the paper ledger (forward-only; volume as Yahoo reports it)."""
    q = pd.read_sql_query(
        "SELECT s.ticker, s.day, q.type, q.volume FROM chain_quotes q JOIN chain_snapshots s ON s.id = q.snapshot_id WHERE q.volume IS NOT NULL", ledger.raw)
    if q.empty:
        return pd.DataFrame(columns=["ticker", "day", "pcr"])
    p = q.pivot_table(index=["ticker", "day"], columns="type", values="volume", aggfunc="sum", fill_value=0.0).reset_index()
    for c in ("C", "P"):
        if c not in p:
            p[c] = 0.0
    p["pcr"] = p["P"] / p["C"].where(p["C"] > 0)
    return p[["ticker", "day", "pcr"]].dropna()


def put_call_ready(df: pd.DataFrame, ticker: str, linked: list[dict]) -> bool:
    """The live put/call joins the model only after min_days of snapshots for that ticker (config factors.linked.put_call_live.min_days)."""
    need = next(f["min_days"] for f in linked if f["name"] == "put_call_live")
    return int((df["ticker"] == ticker).sum()) >= need
