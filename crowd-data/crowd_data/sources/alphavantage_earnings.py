"""Source: Alpha Vantage EARNINGS (the site's own key), for when DoltHub earnings can't be reached.

One request per ticker gives every quarterly report: report date, report time (before or after the
market), EPS reported vs estimated. Written in the same shape as the DoltHub earnings store, so the
strategies don't care which source it came from. The site's plan allows 25 requests a day; research
takes a small slice (config alphavantage.daily_budget), so a full list takes several days. Each rerun
continues where the last one stopped; tickers already stored are skipped.
Key: environment variable alphavantage.key_env (ALPHA_VANTAGE_API_KEY). Never stored or printed.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from ..tickers import build_ticker_table
from .twelvedata_stocks import Budget

SOURCE = "alphavantage_earnings"
WHEN = {"post-market": "After market close", "pre-market": "Before market open"}
COLS = ["report_date", "when", "period_end_date", "reported", "estimate", "surprise", "surprise_pct"]


def http_earnings(cfg: dict):
    a = cfg["alphavantage"]
    key = os.environ.get(a["key_env"], "")
    if not key:
        raise SystemExit(f"set {a['key_env']} first (the site's Alpha Vantage key); nothing fetched")

    def get(symbol: str) -> dict:
        return requests.get(a["api"], params={"function": "EARNINGS", "symbol": symbol, "apikey": key},
                            timeout=cfg["download"]["timeout_seconds"]).json()

    return get


def to_frame(body: dict) -> pd.DataFrame:
    if "quarterlyEarnings" not in body:
        msg = body.get("Note") or body.get("Information") or body.get("Error Message") or "no earnings in reply"
        raise IOError(f"Alpha Vantage: {msg}")
    q = pd.DataFrame(body["quarterlyEarnings"])
    if q.empty:
        return pd.DataFrame(columns=COLS)
    num = lambda c: pd.to_numeric(q.get(c, pd.Series(np.nan, index=q.index)).replace("None", np.nan), errors="coerce")
    out = pd.DataFrame({
        "report_date": pd.to_datetime(q.get("reportedDate"), errors="coerce"),
        "when": q.get("reportTime", pd.Series(None, index=q.index)).map(WHEN),   # unknown stays null
        "period_end_date": pd.to_datetime(q.get("fiscalDateEnding"), errors="coerce"),
        "reported": num("reportedEPS"), "estimate": num("estimatedEPS"), "surprise": num("surprise"),
        "surprise_pct": num("surprisePercentage")})
    return out.dropna(subset=["report_date"]).sort_values("report_date").reset_index(drop=True)


def run(cfg: dict, data_root: Path, get, only: list[str] | None = None, log=print, force: bool = False,
        today: date | None = None, budget: Budget | None = None) -> dict:
    today = today or date.today()
    tickers = sorted({t.upper() for t in only}) if only else sorted(build_ticker_table(cfg)[0]["ticker"])
    out_dir = data_root / "store" / "earnings"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw = data_root / "raw" / SOURCE
    raw.mkdir(parents=True, exist_ok=True)
    budget = budget or Budget(cfg, raw / "usage.json", today=today, section="alphavantage")
    todo = [t for t in tickers if force or not (out_dir / f"{t}.parquet").exists()]
    log(f"Alpha Vantage earnings: {len(todo)} to fetch, {len(tickers) - len(todo)} already stored, "
        f"{budget.left()} research requests left today")
    results = {t: {"ok": True, "skipped": "already stored"} for t in tickers if t not in todo}
    for i, t in enumerate(todo):
        try:
            budget.take()
            df = to_frame(get(t))
        except RuntimeError as exc:
            log(f"{exc}. {len(todo) - i} tickers left: run the same command tomorrow")
            for rest in todo[i:]:
                results[rest] = {"ok": False, "error": "daily budget used up"}
            break
        except Exception as exc:
            results[t] = {"ok": False, "error": str(exc)}
            log(f"{t}: FAILED {exc}")
            continue
        if df.empty:
            results[t] = {"ok": False, "error": "no earnings reports"}
            log(f"{t}: no earnings reports")
            continue
        df.insert(0, "ticker", t)
        df["source"] = SOURCE
        df.to_parquet(out_dir / f"{t}.parquet", index=False)
        results[t] = {"ok": True, "rows": len(df), "with_eps": int(df["reported"].notna().sum())}
        log(f"{t}: {len(df)} report dates, {results[t]['with_eps']} with EPS")
    return {"results": results}
