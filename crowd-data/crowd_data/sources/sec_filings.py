"""Source: SEC EDGAR filing dates (free, timestamped). PROJECT_CONTEXT 2d step 1: 10-Q, 10-K, 8-K and the late
notices (NT 10-Q / NT 10-K) as dated facts, used by cp_news_shock.

    python crowd-data/fetch_filings.py                 (whole watch list)
    python crowd-data/fetch_filings.py --tickers NVDA

Writes store/filings/<TICKER>.parquet: ticker, form, filed (date), accepted (timestamp), source.
Only the filing's form and dates are kept, never its text. A ticker the SEC doesn't list (most ETFs) is
"skipped", not failed. SEC asks automated clients for a User-Agent with a contact; it is read from the
environment variable filings.user_agent_env and never stored or printed.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd
import requests

from ..tickers import build_ticker_table

SOURCE = "sec_edgar"
COLS = ["ticker", "form", "filed", "accepted", "source", "items"]   # items: 8-K item codes ("2.02,9.01"); null when SEC gives none


def http_json(cfg: dict):
    f = cfg["filings"]
    ua = os.environ.get(f["user_agent_env"], "").strip()
    if not ua:
        raise SystemExit(f"set {f['user_agent_env']} first (SEC asks for a name and contact, e.g. "
                         f"\"Ledger research you@example.com\"); nothing fetched")
    gap = 1.0 / max(1, f["max_per_second"])
    last = [0.0]

    def get(url: str) -> dict | None:
        wait = gap - (time.monotonic() - last[0])
        if wait > 0:
            time.sleep(wait)
        last[0] = time.monotonic()
        r = requests.get(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"}, timeout=f["timeout_seconds"])
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    return get


def cik_map(raw: dict) -> dict[str, int]:
    """company_tickers.json: {"0": {"cik_str": 1045810, "ticker": "NVDA", ...}, ...}"""
    return {str(v["ticker"]).upper(): int(v["cik_str"]) for v in (raw or {}).values() if v.get("ticker")}


def _rows(block: dict, ticker: str) -> list[dict]:
    forms, filed = block.get("form") or [], block.get("filingDate") or []
    acc = block.get("acceptanceDateTime") or [None] * len(forms)
    items = block.get("items") or [None] * len(forms)
    return [{"ticker": ticker, "form": f, "filed": d, "accepted": a, "source": SOURCE, "items": it or None}
            for f, d, a, it in zip(forms, filed, acc, items)]


def filings_frame(sub: dict, ticker: str, get, base: str) -> pd.DataFrame:
    """Recent filings plus the older pages the submissions file points to."""
    fl = (sub or {}).get("filings") or {}
    rows = _rows(fl.get("recent") or {}, ticker)
    for extra in fl.get("files") or []:
        page = get(base.rsplit("/", 1)[0] + "/" + extra["name"])
        rows += _rows(page or {}, ticker)
    df = pd.DataFrame(rows, columns=COLS)
    if df.empty:
        return df
    df["filed"] = pd.to_datetime(df["filed"], errors="coerce")
    df["accepted"] = pd.to_datetime(df["accepted"], errors="coerce", utc=True)
    return df.dropna(subset=["filed"]).drop_duplicates().sort_values("filed").reset_index(drop=True)


def run(cfg: dict, root: Path, get, tickers: list[str] | None = None, log=print) -> dict:
    f = cfg["filings"]
    names = [t.upper() for t in tickers] if tickers else list(build_ticker_table(cfg)[0]["ticker"])
    ciks = cik_map(get(f["tickers_url"]))
    out_dir = root / "store" / "filings"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    for t in names:
        cik = ciks.get(t)
        if cik is None:
            results[t] = {"ok": True, "skipped": True, "why": "not listed with the SEC (ETF or foreign filer)"}
            log(f"{t}: skipped (no SEC CIK)")
            continue
        try:
            url = f["submissions_url"].format(cik=f"{cik:010d}")
            df = filings_frame(get(url), t, get, url)
            tmp = out_dir / f"{t}.parquet.tmp"
            df.to_parquet(tmp, index=False)
            tmp.replace(out_dir / f"{t}.parquet")
            results[t] = {"ok": True, "rows": len(df)}
            log(f"{t}: {len(df)} filings")
        except Exception as e:  # noqa: BLE001 - one ticker failing never stops the rest
            results[t] = {"ok": False, "error": str(e)[:200]}
            log(f"{t}: FAILED {e}")
    return {"results": results}


def read_filings(root: Path, ticker: str) -> pd.DataFrame | None:
    p = root / "store" / "filings" / f"{ticker}.parquet"
    return pd.read_parquet(p) if p.exists() else None
