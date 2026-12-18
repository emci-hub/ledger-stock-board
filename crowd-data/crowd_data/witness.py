"""Witness / person card (Amendment 4, Test 3). Roster calendars/speakers.csv, appearances calendars/speaker_events.csv.
Everything is as-of: a speaker's track record at an event uses ONLY that speaker's EARLIER events; an event with no dated prior stance before it is not used.
"confidence_on_tape" is a post-event tag shown on the card, never read here."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

STANCE_SIGN = {"bullish": 1.0, "neutral": 0.0, "bearish": -1.0}
WITNESS_COLUMNS = ["wit_event", "wit_power", "wit_stance", "wit_track_n", "wit_track_med", "wit_track_up", "wit_n_events"]


def load_roster(path: Path) -> pd.DataFrame:
    d = pd.read_csv(path, comment="#", dtype=str).fillna("")
    d["power_level"] = pd.to_numeric(d["power_level"], errors="coerce")
    bad = d[~d["power_level"].isin([1, 2, 3])]
    if len(bad):
        raise ValueError(f"power_level must be 1-3: {list(bad['speaker'])}")
    return d


def load_events(path: Path) -> tuple[pd.DataFrame, list[str]]:
    """Returns (usable events, reasons rows were left out). Usable = sourced, retrieved, and a prior stance dated strictly before the event."""
    d = pd.read_csv(path, comment="#", dtype=str).fillna("")
    d["event_date"] = pd.to_datetime(d["event_date"], errors="coerce")
    d["prior_stance_date"] = pd.to_datetime(d["prior_stance_date"], errors="coerce")
    why, keep = [], []
    for r in d.itertuples():
        name = f"{r.speaker} {str(r.event_date)[:10]}"
        if pd.isna(r.event_date):
            why.append(f"{name}: no event date")
        elif not r.source_url.strip() or not r.retrieved.strip():
            why.append(f"{name}: no source or retrieval date")
        elif r.prior_stance.strip().lower() not in STANCE_SIGN and r.prior_stance.strip().lower() != "none":
            why.append(f"{name}: prior_stance must be bullish|neutral|bearish|none")
        elif r.prior_stance.strip().lower() != "none" and (pd.isna(r.prior_stance_date) or not r.prior_stance_date < r.event_date):
            why.append(f"{name}: prior stance not dated strictly before the event")
        else:
            keep.append(r.Index)
    return d.loc[keep].reset_index(drop=True), why


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (float(c - h), float(c + h))


def attach_track(events: pd.DataFrame, moves: pd.DataFrame, horizon_col: str, min_n: int) -> pd.DataFrame:
    """moves: one row per (ticker, event_date) with the SMH-adjusted move over `horizon_col` ("m1" or "m5"), known only after the event.
    For each event the track record is computed from this speaker's strictly EARLIER events whose move is known by the event date."""
    ev = events.merge(moves[["ticker", "event_date", horizon_col]], on=["ticker", "event_date"], how="left").sort_values(["speaker", "event_date"]).reset_index(drop=True)
    n, med, up = [], [], []
    for r in ev.itertuples():
        prior = ev[(ev["speaker"] == r.speaker) & (ev["event_date"] < r.event_date) & ev[horizon_col].notna()]
        n.append(len(prior))
        med.append(float(prior[horizon_col].median()) if len(prior) >= min_n else np.nan)
        up.append(float((prior[horizon_col] > 0).mean()) if len(prior) >= min_n else np.nan)
    ev["track_n"], ev["track_med"], ev["track_up"] = n, med, up
    ev["too_few"] = ev["track_n"] < min_n
    return ev


def day_features(events: pd.DataFrame, roster: pd.DataFrame, dates: pd.DatetimeIndex, tickers: list[str]) -> pd.DataFrame:
    """One row per (ticker, date) for the model: a speaker event on that date for the company (or a macro speaker on any name). Power and signed stance only;
    track record columns are NaN until the card has min_n earlier cases. No event = wit_event 0 and the rest NaN (never 0)."""
    pw = dict(zip(roster["speaker"], roster["power_level"]))
    rows = []
    macro = events[events["ticker"].str.lower() == "macro"]
    for t in tickers:
        own = events[events["ticker"].str.upper() == t.upper()]
        for src in (own, macro):
            for r in src.itertuples():
                rows.append({"ticker": t, "date": r.event_date, "wit_power": float(pw.get(r.speaker, np.nan)),
                             "wit_stance": STANCE_SIGN.get(r.prior_stance.strip().lower(), np.nan)})
    base = pd.MultiIndex.from_product([tickers, pd.DatetimeIndex(dates)], names=["ticker", "date"]).to_frame(index=False)
    base["wit_n_events"] = 0.0
    if rows:
        ev = pd.DataFrame(rows).groupby(["ticker", "date"]).agg(wit_power=("wit_power", "max"), wit_stance=("wit_stance", "mean"), wit_n_events=("wit_power", "size")).reset_index()
        base = base.drop(columns="wit_n_events").merge(ev, on=["ticker", "date"], how="left")
        base["wit_n_events"] = base["wit_n_events"].fillna(0.0)
    else:
        base["wit_power"], base["wit_stance"] = np.nan, np.nan
    base["wit_event"] = (base["wit_n_events"] > 0).astype("float64")
    for c in ("wit_track_n", "wit_track_med", "wit_track_up"):
        base[c] = np.nan
    return base[["ticker", "date"] + WITNESS_COLUMNS]


def bucket_table(rows: pd.DataFrame, horizon_cols: list[str], min_n: int, alpha: float, n_tests: int) -> list[dict]:
    """rows: one per event day with 'wx_composite' (sign of the weather read), 'wit_stance' and the SMH-adjusted moves. Buckets agree / fights / no read.
    Each bucket x horizon reports n, median move, % up with a Wilson band at alpha/n_tests (Bonferroni), and 'direction_ok' only when n >= min_n AND the band excludes 0.5."""
    from statistics import NormalDist
    z = NormalDist().inv_cdf(1 - alpha / n_tests / 2)
    sw, ss = np.sign(rows["wx_composite"]), np.sign(rows["wit_stance"])
    bucket = np.where(sw.isna() | ss.isna() | (sw == 0) | (ss == 0), "no read", np.where(sw == ss, "agree", "fights"))
    out = []
    for b in ("agree", "fights", "no read"):
        for h in horizon_cols:
            m = rows.loc[bucket == b, h].dropna()
            k, n = int((m > 0).sum()), int(len(m))
            lo, hi = wilson(k, n, z)
            out.append({"bucket": b, "horizon": h, "n": n, "median": float(m.median()) if n else np.nan, "pct_up": (k / n) if n else np.nan, "lo": lo, "hi": hi,
                        "direction_ok": bool(n >= min_n and (lo > 0.5 or hi < 0.5))})
    return out
