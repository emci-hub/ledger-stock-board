"""Source: Twelve Data daily bars (the site's own key), the fast way to get stock prices.

Three requests per ticker, each returning every day since training.stock_history_start:
  adjust=none    RAW prices (option strikes are unadjusted, so the options join needs the raw close)
  adjust=splits  split-adjusted
  adjust=all     split + dividend adjusted
The split and dividend factors are read straight off adjusted / raw (adjust.factors_from_adjusted), so
no split table is needed: DoltHub's table listed some splits twice, stored "5-for-1" as 4, and missed
reverse splits (cross-check 2026-12-09: AMZN/GOOGL 20x, POET 10x, TSLA 1.25x off).

Key: environment variable named in config twelvedata.key_env (TWELVE_DATA_API_KEY, same as the site).
Never stored or printed. Rate limit: a rolling one-minute window plus a daily budget for research,
so the site's own quota is left alone (PROJECT_CONTEXT rev 18: research slice).
Daily use is cheap: a ticker already in the library only fetches its last few raw days (1 credit). A full
3-credit refresh happens every twelvedata.full_refresh_days, or at once when the new days show a split-sized move.
When Twelve Data's research budget is used up, the same steps run on the next vendor in the list (FMP, with its
own research slice), so a run never has to wait for the daily reset. Every row says which vendor it came from.
"""
from __future__ import annotations

import json
import os
import time
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from ..adjust import VENDOR_BASIS, apply_spinoffs, factors_from_adjusted
from ..tickers import build_ticker_table
from .dolthub_stocks import write_ticker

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

    def get(symbol: str, start: date, end: date, adjust: str = "none") -> dict:
        # Twelve Data treats a date-only end_date as exclusive (found 2026-12-15: every run stopped one session short). Ask one day past `end`, then keep only CLOSED sessions (date < end),
        # so a half-finished session is never stored as a full bar.
        r = requests.get(t["api"], timeout=cfg["download"]["timeout_seconds"], params={
            "symbol": symbol, "interval": "1day", "start_date": str(start), "end_date": str(end + timedelta(days=1)),
            "outputsize": t["outputsize"], "adjust": adjust, "order": "asc", "apikey": key})
        body = r.json()
        if isinstance(body.get("values"), list):
            body["values"] = [v for v in body["values"] if str(v.get("datetime", ""))[:10] < str(end)]
        return body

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


@dataclass
class Vendor:
    name: str          # raw/<name>/ cache folder and the store's `source` value
    series: object     # (symbol, start, end, adjust=none|splits|all) -> body
    parse: object      # (body, ticker) -> rows
    budget: Budget


KINDS = (("none", ""), ("splits", ".splits"), ("all", ".all"))     # adjust mode -> raw cache file suffix


def _fresh_raw(p: Path, today: date, days: int) -> bool:
    if not p.exists():
        return False
    d = pd.read_parquet(p, columns=["date"])["date"]
    return len(d) > 0 and pd.Timestamp(pd.to_datetime(d).max()) >= pd.Timestamp(today - timedelta(days=days))


def _stored(out_dir: Path, t: str, first: str | None = None) -> dict | None:
    """What the library holds for t, if it was written the current way (vendor factors).
    first: config adjust.history_start_overrides for t; a file starting earlier is redone from the saved raw."""
    p = out_dir / f"{t}.parquet"
    if not p.exists():
        return None
    df = pd.read_parquet(p, columns=None)
    if "adjust_basis" not in df.columns or not (df["adjust_basis"] == VENDOR_BASIS).all():
        return None                                   # written before the 2026-12-09 split fix: redo in full
    if first and pd.Timestamp(df["date"].min()) < pd.Timestamp(first):
        return None                                   # holds another company's years (override added later)
    return {"source": str(df["source"].iloc[-1]), "last": pd.Timestamp(df["date"].max())}


class _FullRefreshLog:
    def __init__(self, path: Path):
        self.path = path
        self.d = json.loads(path.read_text()) if path.exists() else {}

    def age_days(self, t: str, today: date) -> int | None:
        return (today - date.fromisoformat(self.d[t])).days if t in self.d else None

    def mark(self, t: str, today: date) -> None:
        self.d[t] = str(today)
        self.path.write_text(json.dumps(self.d, indent=1, sort_keys=True))


def _full(v: Vendor, t: str, start: date, today: date, raw_dir: Path, force: bool, fresh: int) -> dict:
    got = {}
    for mode, suffix in KINDS:
        cached = raw_dir / f"{t}{suffix}.parquet"
        if not force and _fresh_raw(cached, today, fresh):
            got[mode] = pd.read_parquet(cached)              # downloaded earlier: no credit spent
        else:
            v.budget.take()
            got[mode] = v.parse(v.series(t, start, today, adjust=mode), t)
            got[mode].to_parquet(cached, index=False)
    return got


def _tail(v: Vendor, t: str, last: pd.Timestamp, today: date, raw_dir: Path, cfg: dict) -> dict | None:
    """Just the newest raw days, appended to the saved raw file. None = a split-sized move: needs a full refresh."""
    td = cfg["twelvedata"]
    v.budget.take()
    new = v.parse(v.series(t, (last - pd.Timedelta(days=td["tail_overlap_days"])).date(), today, adjust="none"), t)
    old = pd.read_parquet(raw_dir / f"{t}.parquet")
    both = pd.concat([old, new]).assign(date=lambda d: pd.to_datetime(d["date"]))
    both = both.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    moves = both["close"].pct_change().abs() * 100
    if (moves[both["date"] > last] > td["split_check_move_pct"]).any():
        return None
    both.to_parquet(raw_dir / f"{t}.parquet", index=False)
    return {"none": both, "splits": pd.read_parquet(raw_dir / f"{t}.splits.parquet"),
            "all": pd.read_parquet(raw_dir / f"{t}.all.parquet")}


def run(cfg: dict, data_root: Path, series, only: list[str] | None = None, log=print,
        force: bool = False, today: date | None = None, budget: Budget | None = None,
        fallbacks: list[Vendor] = (), out_dir: Path | None = None) -> dict:
    """out_dir: where the library files go (default store/stocks; a vendor test writes a backup copy instead)."""
    today = today or date.today()
    if only:
        tickers = sorted({t.upper() for t in only})
    elif (cfg.get("league") or {}).get("universe_ai"):                 # the live list: frozen AI-only names + benchmarks + pillars (about 45 calls, not 119)
        from crowd_data import universe as UNI
        tickers = UNI.live_prices(cfg)
    else:
        tickers = sorted(set(build_ticker_table(cfg)[0]["ticker"]) | {t.upper() for t in cfg["twelvedata"].get("daily_extra", [])})
    start = date.fromisoformat(cfg["training"]["stock_history_start"])
    out_dir = out_dir or data_root / "store" / "stocks"
    out_dir.mkdir(parents=True, exist_ok=True)
    td = cfg["twelvedata"]
    raw_root = data_root / "raw"
    if series is not None:
        budget = budget or Budget(cfg, raw_root / SOURCE / "usage.json", today=today)
    vendors = ([Vendor(SOURCE, series, to_rows, budget)] if series is not None else []) + list(fallbacks)
    for v in vendors:
        (raw_root / v.name).mkdir(parents=True, exist_ok=True)
    logs = {v.name: _FullRefreshLog(raw_root / v.name / "full_refresh.json") for v in vendors}
    fresh = td["fresh_days"]

    results, todo = {}, []
    for t in tickers:
        s = _stored(out_dir, t, cfg.get("adjust", {}).get("history_start_overrides", {}).get(t))
        if s and not force and (pd.Timestamp(today) - s["last"]).days <= td["update_after_days"]:
            results[t] = {"ok": True, "skipped": "up to date"}
        else:
            todo.append((t, s))
    log(f"stock prices: {len(todo)} to update, {len(results)} already up to date. Credits left today: "
        + ", ".join(f"{v.name} {v.budget.left()}" for v in vendors)
        + f" (full download {len(KINDS)} per ticker, daily update 1)")
    spent = set()
    for i, (t, s) in enumerate(todo, 1):
        res = None
        for v in vendors:
            if v.name in spent:
                continue
            raw_dir = raw_root / v.name
            age = logs[v.name].age_days(t, today)
            can_tail = (s and not force and s["source"] == v.name and age is not None
                        and age < td["full_refresh_days"]
                        and all((raw_dir / f"{t}{x}.parquet").exists() for _, x in KINDS))
            try:
                got = _tail(v, t, s["last"], today, raw_dir, cfg) if can_tail else None
                if got is None:
                    if can_tail:
                        log(f"{t}: big move in the new days (split?): full refresh")
                    got = _full(v, t, start, today, raw_dir, force or can_tail, fresh)
                    logs[v.name].mark(t, today)
            except RuntimeError as exc:              # this vendor's budget is used up: next vendor
                log(f"{v.name}: {exc}")
                spent.add(v.name)
                continue
            except Exception as exc:
                log(f"{t}: {v.name} failed ({exc})" + ("; trying the next source" if v is not vendors[-1] else ""))
                res = {"ok": False, "error": f"{v.name}: {exc}"}
                continue
            if got["none"].empty:
                res = {"ok": False, "error": f"no rows from {v.name}"}
                continue
            a = cfg["adjust"]
            factors, notes = factors_from_adjusted(got["none"], got["splits"], got["all"], a["factor_step_pct"],
                                                   a["split_ratio_max_denominator"], a["split_ratio_tolerance_pct"],
                                                   a["dividend_check"])
            log(f"[{i}/{len(todo)}] {time.strftime('%H:%M:%S')} {v.name}")
            res = write_ticker(t, got["none"], None, None, out_dir, v.name, log, cfg=cfg, factors=factors,
                               factor_notes=notes)
            break
        if res is None:
            res = {"ok": False, "error": "daily budget used up"}
        results[t] = res
        if len(spent) == len(vendors):
            log("every source's research budget is used up for today; run the same command tomorrow to finish")
            for rest, _ in todo[i:]:
                results[rest] = {"ok": False, "error": "daily budget used up"}
            break
    if any(v.get("ok") and not v.get("skipped") for v in results.values()):
        apply_spinoffs(out_dir, cfg["adjust"].get("spinoffs"), cfg["adjust"]["spinoff_search_days"], log)
    return {"results": results, "credits_used_today": budget.used if budget else 0,
            "credits_used_by_source": {v.name: v.budget.used for v in vendors}}
