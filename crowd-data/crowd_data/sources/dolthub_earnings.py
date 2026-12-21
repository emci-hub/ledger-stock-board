"""Source: DoltHub post-no-preference/earnings (report dates + EPS reported vs estimate, mostly 2020 on).

earnings_calendar gives report dates ("when" = before/after market); eps_history gives reported and
estimated EPS by fiscal period end. Each report date is matched to the latest period that ended within
earnings.max_days_period_to_report days before it. Unmatched values stay null.
Writes <data_root>/store/earnings/<TICKER>.parquet; raw tables kept in raw/dolthub_earnings/.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..dolthub import Dolt, JsonGetter
from ..tickers import build_ticker_table

SOURCE = "dolthub_earnings"


def join(cal: pd.DataFrame, eps: pd.DataFrame, max_days: int) -> pd.DataFrame:
    cal = cal.copy()
    cal["date"] = pd.to_datetime(cal["date"])
    cal = cal.sort_values("date")
    eps = eps.copy()
    eps["period_end_date"] = pd.to_datetime(eps["period_end_date"])
    for c in ("reported", "estimate"):
        eps[c] = pd.to_numeric(eps[c], errors="coerce")
    eps = eps.sort_values("period_end_date")
    m = pd.merge_asof(cal, eps[["period_end_date", "reported", "estimate"]], left_on="date",
                      right_on="period_end_date", direction="backward",
                      tolerance=pd.Timedelta(days=max_days))
    m["surprise"] = m["reported"] - m["estimate"]
    m["surprise_pct"] = (m["surprise"] / m["estimate"].abs()).where(m["estimate"].abs() > 0) * 100
    return m.rename(columns={"date": "report_date"})[
        ["report_date", "when", "period_end_date", "reported", "estimate", "surprise", "surprise_pct"]]


def run(cfg: dict, data_root: Path, get: JsonGetter, only: list[str] | None = None, log=print, sleep=None) -> dict:
    if only:
        tickers = sorted({t.upper() for t in only})
    else:
        from .. import universe as UNI          # the frozen AI list too: CLS sat in no map layer and so had no earnings file
        tickers = sorted(set(build_ticker_table(cfg)[0]["ticker"]) | UNI.frozen(cfg))
    dolt = Dolt(cfg, cfg["dolthub"]["earnings_repo"], get, **({"sleep": sleep} if sleep else {}))
    cal = pd.DataFrame(dolt.small_table("earnings_calendar", tickers), columns=["act_symbol", "date", "when"])
    eps = pd.DataFrame(dolt.small_table("eps_history", tickers),
                       columns=["act_symbol", "period_end_date", "reported", "estimate"])
    raw = data_root / "raw" / SOURCE
    raw.mkdir(parents=True, exist_ok=True)
    cal.to_parquet(raw / "earnings_calendar.parquet", index=False)
    eps.to_parquet(raw / "eps_history.parquet", index=False)
    out = data_root / "store" / "earnings"
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for t in tickers:
        c = cal[cal["act_symbol"] == t]
        if c.empty:                     # ETFs never report; a new listing may not have yet. Not a failure.
            results[t] = {"ok": True, "skipped": "no earnings dates in DoltHub (ETF or new listing)"}
            log(f"{t}: no earnings dates (ETF or new listing)")
            continue
        df = join(c, eps[eps["act_symbol"] == t], cfg["earnings"]["max_days_period_to_report"])
        df.insert(0, "ticker", t)
        df["source"] = SOURCE
        df.to_parquet(out / f"{t}.parquet", index=False)
        results[t] = {"ok": True, "rows": len(df), "with_eps": int(df["reported"].notna().sum())}
        log(f"{t}: {len(df)} report dates, {results[t]['with_eps']} with EPS")
    return {"results": results, "api_calls": dolt.calls}
