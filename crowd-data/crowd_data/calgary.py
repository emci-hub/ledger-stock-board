"""One place for shown times (emci 2026-12-17): every displayed timestamp is Calgary time (America/Edmonton, "MT"), never ET or UTC.
Market logic (the 09:30 / 16:00 bell, landing sessions) stays in New York time; only what a person reads is converted here."""
from __future__ import annotations

import pandas as pd

ZONE = "America/Edmonton"
MARKET_ZONE = "America/New_York"


def to_calgary(ts) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    t = t.tz_localize("UTC") if t.tzinfo is None else t
    return t.tz_convert(ZONE)


def show(ts) -> str:
    """'2026-12-17 08:30 MT' for any tz-aware (or UTC-assumed) timestamp; 'unknown' when there is none."""
    if ts is None or (not isinstance(ts, str) and pd.isna(ts)):
        return "unknown"
    return to_calgary(ts).strftime("%Y-%m-%d %H:%M MT")


def market_clock(hh: int, mm: int, day: str) -> pd.Timestamp:
    """A New York wall time on a given day, as an absolute timestamp (used for the bell: 09:30 / 16:00 ET)."""
    return pd.Timestamp(f"{day} {hh:02d}:{mm:02d}").tz_localize(MARKET_ZONE)


def tz_is_current() -> bool:
    """Alberta moved to permanent UTC-6 on 2026-11-01 (no more fall-back). A time database older than that shows UTC-7 in winter and every
    shown time would be an hour off; the proof report prints this check, and `pip install -U tzdata` fixes it."""
    return pd.Timestamp("2026-12-17 12:00", tz="UTC").tz_convert(ZONE).utcoffset() == pd.Timedelta(hours=-6)
