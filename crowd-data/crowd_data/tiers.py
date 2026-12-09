"""History tiers: FULL / PARTIAL / NEW, computed from the data itself, with a change log."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

FULL, PARTIAL, NEW, NO_DATA = "FULL", "PARTIAL", "NEW", "NO_DATA"
DAYS_PER_YEAR = 365.25


@dataclass
class TickerStats:
    """What the checks measured for one ticker. Dates are None when a source has nothing."""
    ticker: str
    stock_first: date | None
    stock_last: date | None
    option_days_in_window: int = 0      # distinct trading days with option quotes inside the training window
    missing_day_pct: float = 0.0        # % of expected NYSE trading days missing from stock data


def _years(a: date, b: date) -> float:
    return (b - a).days / DAYS_PER_YEAR


def compute_tier(s: TickerStats, as_of: date, cfg: dict) -> tuple[str, str]:
    """Return (tier, plain-English reason)."""
    c = cfg["tiers"]
    if s.stock_first is None:
        return NO_DATA, "no stock data in any source"
    trading_years = _years(s.stock_first, as_of)
    if trading_years < c["new_max_years"]:
        return NEW, f"{trading_years:.2f} years of trading history (under {c['new_max_years']})"
    stock_years = _years(s.stock_first, s.stock_last or as_of)
    option_years = s.option_days_in_window / 252
    if s.missing_day_pct > c["max_missing_day_pct"]:
        return PARTIAL, f"{s.missing_day_pct:.1f}% trading days missing (over {c['max_missing_day_pct']}%)"
    if stock_years >= c["full_min_stock_years"] and option_years >= c["full_min_option_years"]:
        return FULL, f"{stock_years:.1f}y stock, {option_years:.1f}y options in window"
    return PARTIAL, f"{stock_years:.1f}y stock, {option_years:.1f}y options in window ({c['thin_sample_label']})"


def apply_tiers(
    previous: pd.DataFrame | None, stats: list[TickerStats], as_of: date, cfg: dict
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Recompute every tier. Returns (tier table, change log rows for this run).

    A change is logged with date, old tier, new tier and reason, whether it is a promotion
    (NEW -> PARTIAL -> FULL as history builds) or a drop caused by a data problem.
    """
    prev = {} if previous is None or previous.empty else dict(zip(previous["ticker"], previous["tier"]))
    rows, changes = [], []
    for s in stats:
        tier, reason = compute_tier(s, as_of, cfg)
        rows.append({"ticker": s.ticker, "tier": tier, "reason": reason, "as_of": pd.Timestamp(as_of),
                     "train_ok": tier == FULL, "oos_only": tier == PARTIAL,
                     "label": cfg["tiers"]["new_label"] if tier == NEW else
                              cfg["tiers"]["thin_sample_label"] if tier == PARTIAL else ""})
        old = prev.get(s.ticker)
        if old != tier:
            changes.append({"date": pd.Timestamp(as_of), "ticker": s.ticker, "old_tier": old,
                            "new_tier": tier, "reason": reason})
    table = pd.DataFrame(rows, columns=["ticker", "tier", "reason", "as_of", "train_ok", "oos_only", "label"])
    log = pd.DataFrame(changes, columns=["date", "ticker", "old_tier", "new_tier", "reason"])
    return table, log
