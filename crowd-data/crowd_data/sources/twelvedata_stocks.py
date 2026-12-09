"""Source: Twelve Data daily bars (the site's own key), the fast way to get stock prices.

One request per ticker returns every day since training.stock_history_start, RAW (adjust=none):
option strikes are unadjusted, so the raw close is what the options join needs. Splits and
dividends still come from DoltHub's small split/dividend tables (two quick queries) and the same
adjust() makes the adj_* columns, exactly as for the DoltHub source.

Key: environment variable named in config twelvedata.key_env (TWELVE_DATA_API_KEY, same as the site).
Never stored or printed. Rate limit: a rolling one-minute window plus a daily budget for research,
so the site's own quota is left alone (PROJECT_CONTEXT rev 18: research slice).
A ticker already in the store from this source, up to date, is skipped unless --force.
"""
from __future__ import annotations

import json
import os
import time
from collections import deque
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from ..dolthub import Dolt, JsonGetter
from ..tickers import build_ticker_table
from .dolthub_stocks import corporate_actions, write_ticker

SOURCE = "twelvedata"


class Budget:
    """Rolling per-minute window + a per-day credit count kept in raw/twelvedata/usage.json."""

    def __init__(self, cfg: dict, path: Path, clock=time.monotonic, sleep=time.sleep, today=None,
                 section: str = "twelvedata"):
        t = cfg[section]
        self.name = section
        self.per_min, self.per_day = t["max_per_minute"], t["daily_budget"]
        self.path, self.clock, self.sleep = path, clock, sleep
        self.day = str(today or date.today())
        self.hits: deque = deque()
        u = json.loads(path.read_text()) if path.exists() else {}
        self.used = u.get("used", 0) if u.get("day") == self.day else 0

    def left(self) -> int:
        return self.per_day - self.used

    def take(self) -> None:
        if self.left() <= 0:
            raise RuntimeError(f"{self.name} research budget used up for today ({self.per_day}); run again tomorrow")
        while True:
            now = self.clock()
            while self.hits and now - self.hits[0] >= 60:
                self.hits.popleft()
            if len(self.hits) < self.per_min:
                break
            self.sleep(60 - (now - self.hits[0]) + 0.5)
        self.hits.append(self.clock())
        self.used += 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"day": self.day, "used": self.used}))


def http_series(cfg: dict):
    t = cfg["twelvedata"]
    key = os.environ.get(t["key_env"], "")
    if not key:
        raise SystemExit(f"set {t['key_env']} first (the site's Twelve Data key); nothing fetched")

    def get(symbol: str, start: date, end: date) -> dict:
        r = requests.get(t["api"], timeout=cfg["download"]["timeout_seconds"], params={
            "symbol": symbol, "interval": "1day", "start_date": str(start), "end_date": str(end),
            "outputsize": t["outputsize"], "adjust": "none", "order": "asc", "apikey": key})
        return r.json()

    return get


def to_rows(body: dict, ticker: str) -> pd.DataFrame:
    if body.get("status") != "ok":
        raise IOError(f"Twelve Data: {body.get('code')} {body.get('message', 'no data')}")
    v = pd.DataFrame(body.get("values", []))
    if v.empty:
        return pd.DataFrame(columns=["date", "act_symbol", "open", "high", "low", "close", "volume"])
    v = v.rename(columns={"datetime": "date"})
    v["act_symbol"] = ticker
    for c in ("open", "high", "low", "close", "volume"):
        v[c] = pd.to_numeric(v.get(c), errors="coerce")          # missing stays null, never 0
    return v[["date", "act_symbol", "open", "high", "low", "close", "volume"]]


def _fresh(out_dir: Path, t: str, today: date, days: int) -> bool:
    p = out_dir / f"{t}.parquet"
    if not p.exists():
        return False
    df = pd.read_parquet(p, columns=["date", "source"])
    return (df["source"] == SOURCE).all() and pd.Timestamp(df["date"].max()) >= pd.Timestamp(today - timedelta(days=days))


def _fresh_raw(p: Path, today: date, days: int) -> bool:
    if not p.exists():
        return False
    d = pd.read_parquet(p, columns=["date"])["date"]
    return len(d) > 0 and pd.Timestamp(pd.to_datetime(d).max()) >= pd.Timestamp(today - timedelta(days=days))


def run(cfg: dict, data_root: Path, series, dolt_get: JsonGetter, only: list[str] | None = None, log=print,
        force: bool = False, today: date | None = None, budget: Budget | None = None) -> dict:
    today = today or date.today()
    tickers = sorted({t.upper() for t in only}) if only else sorted(build_ticker_table(cfg)[0]["ticker"])
    start = date.fromisoformat(cfg["training"]["stock_history_start"])
    out_dir = data_root / "store" / "stocks"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = data_root / "raw" / SOURCE
    raw_dir.mkdir(parents=True, exist_ok=True)
    budget = budget or Budget(cfg, raw_dir / "usage.json", today=today)
    todo = [t for t in tickers if force or not _fresh(out_dir, t, today, cfg["twelvedata"]["fresh_days"])]
    log(f"Twelve Data: {len(todo)} to fetch, {len(tickers) - len(todo)} already up to date, "
        f"{budget.left()} research credits left today")
    dolt = Dolt(cfg, cfg["dolthub"]["stocks_repo"], dolt_get)
    try:
        splits, divs = corporate_actions(dolt, todo, raw_dir) if todo else (None, None)   # own copy: no clash
        actions_ok = True
    except Exception as exc:
        # No split/dividend data right now: still download the raw prices (saved in raw/twelvedata/), but don't
        # write the library with unadjusted numbers pretending to be adjusted. A rerun finishes from the saved files.
        splits = divs = None
        actions_ok = False
        log(f"splits/dividends unavailable ({exc}). Prices will be saved raw; run the same command again later "
            "to finish (no Twelve Data credits spent on tickers already downloaded)")
    results = {t: {"ok": True, "skipped": "up to date"} for t in tickers if t not in todo}
    for i, t in enumerate(todo, 1):
        cached = raw_dir / f"{t}.parquet"
        try:
            if not force and _fresh_raw(cached, today, cfg["twelvedata"]["fresh_days"]):
                rows = pd.read_parquet(cached)                 # downloaded earlier: no credit spent
            else:
                budget.take()
                rows = to_rows(series(t, start, today), t)
        except RuntimeError as exc:                 # budget used up: stop cleanly, rerun tomorrow resumes
            log(str(exc))
            for rest in todo[i - 1:]:
                results[rest] = {"ok": False, "error": "daily budget used up"}
            break
        except Exception as exc:
            results[t] = {"ok": False, "error": str(exc)}
            log(f"[{i}/{len(todo)}] {t}: FAILED {exc}")
            continue
        rows.to_parquet(cached, index=False)
        log(f"[{i}/{len(todo)}] {time.strftime('%H:%M:%S')}")
        if not actions_ok:
            results[t] = {"ok": False, "error": "raw prices saved; splits/dividends unavailable, rerun later"}
            log(f"{t}: {len(rows)} days saved raw (library not written yet)")
            continue
        results[t] = write_ticker(t, rows, splits, divs, out_dir, SOURCE, log)
    return {"results": results, "credits_used_today": budget.used}
