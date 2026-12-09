"""Source: DoltHub post-no-preference/options (single-stock option chains, about 2019 onward).

Columns: date, act_symbol, expiration, strike, call_put, bid, ask, vol (= IMPLIED VOLATILITY, renamed iv),
delta, gamma, theta, vega, rho. No open interest, no option volume, no underlying price:
those stay null except underlying_close, joined from store/stocks/<TICKER>.parquet (raw close).
Only ~3 expiries 2-7 weeks out per day.

Two ways to read it, same output:
  local clone (recommended): `dolt clone post-no-preference/options`, set dolthub.options_clone_dir
  SQL API: one day per request, ticker list halved when too big (many hours for the whole list)
Raw results are kept per year in <data_root>/raw/dolthub_options/<year>.parquet (+ .json ticker list).
Each year is read in dolthub.options_progress_days slices; after each slice a progress line is printed
and a checkpoint (<year>.partial.parquet + .partial.json) saved, so Ctrl+C and the same command resume.
"""
from __future__ import annotations

import io
import json
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from ..clean_options import underlying_closes, write_clean
from ..dolthub import Dolt, JsonGetter, _quote_list
from ..tickers import build_ticker_table

SOURCE = "dolthub_options"
COLS = ["date", "act_symbol", "expiration", "strike", "call_put", "bid", "ask", "vol", "delta", "gamma",
        "theta", "vega", "rho"]


def local_reader(cfg: dict, run=subprocess.run):
    """Query the cloned database with the dolt CLI. Returns reader(tickers, start, end) -> DataFrame."""
    d = cfg["dolthub"]
    folder = Path(d["options_clone_dir"])

    def read(tickers: list[str], start: date, end: date) -> pd.DataFrame:
        sql = (f"SELECT {', '.join('`' + c + '`' for c in COLS)} FROM option_chain "
               f"WHERE date >= '{start}' AND date <= '{end}' AND act_symbol IN ({_quote_list(tickers)})")
        out = run([d["dolt_exe"], "sql", "-r", "csv", "-q", sql], cwd=folder, capture_output=True, text=True,
                  check=True)
        return pd.read_csv(io.StringIO(out.stdout)) if out.stdout.strip() else pd.DataFrame(columns=COLS)

    return read


def api_reader(cfg: dict, get: JsonGetter, sleep=None):
    dolt = Dolt(cfg, cfg["dolthub"]["options_repo"], get, **({"sleep": sleep} if sleep else {}))
    dolt.cfg = {**cfg["dolthub"], "window_days": cfg["dolthub"]["options_api_window_days"]}

    def read(tickers: list[str], start: date, end: date) -> pd.DataFrame:
        return pd.DataFrame(dolt.range("option_chain", tickers, start, end, columns=", ".join(COLS)), columns=COLS)

    read.dolt = dolt
    return read


def _year_done(raw_dir: Path, year: int, tickers: list[str], today: date) -> bool:
    side = raw_dir / f"{year}.json"
    if year >= today.year or not side.exists() or not (raw_dir / f"{year}.parquet").exists():
        return False
    return set(tickers) <= set(json.loads(side.read_text())["tickers"])


def _load_partial(raw_dir: Path, year: int, tickers: list[str]) -> tuple[list[pd.DataFrame], date | None]:
    side, data = raw_dir / f"{year}.partial.json", raw_dir / f"{year}.partial.parquet"
    if not side.exists() or not data.exists():
        return [], None
    meta = json.loads(side.read_text())
    if not set(tickers) <= set(meta["tickers"]):
        return [], None
    return [pd.read_parquet(data)], date.fromisoformat(meta["through"])


def _save_partial(raw_dir: Path, year: int, tickers: list[str], parts: list[pd.DataFrame], through: date) -> None:
    data = raw_dir / f"{year}.partial.parquet"
    tmp = data.with_suffix(".tmp")
    _concat(parts).to_parquet(tmp, index=False)
    tmp.replace(data)
    (raw_dir / f"{year}.partial.json").write_text(json.dumps({"tickers": tickers, "through": through.isoformat()}))


def _concat(parts: list[pd.DataFrame]) -> pd.DataFrame:
    parts = [p for p in parts if len(p)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=COLS)


def fetch_year(cfg: dict, reader, tickers: list[str], year: int, lo: date, hi: date, raw_dir: Path, log) -> pd.DataFrame:
    """Read one year in slices, printing a line and saving a checkpoint after each."""
    parts, through = _load_partial(raw_dir, year, tickers)
    if through:
        log(f"options {year}: resuming after {through} ({sum(len(p) for p in parts)} rows already saved)")
        lo = through + timedelta(days=1)
    step = timedelta(days=cfg["dolthub"]["options_progress_days"])
    t0 = time.monotonic()
    cur = lo
    while cur <= hi:
        stop = min(cur + step - timedelta(days=1), hi)
        parts.append(reader(tickers, cur, stop))
        _save_partial(raw_dir, year, tickers, parts, stop)
        log(f"  options {year} through {stop}: {sum(len(p) for p in parts)} rows, "
            f"{time.strftime('%H:%M:%S')} ({time.monotonic() - t0:.0f}s this year)")
        cur = stop + timedelta(days=1)
    return _concat(parts)


def run(cfg: dict, data_root: Path, reader, only: list[str] | None = None, log=print,
        today: date | None = None) -> dict:
    today = today or date.today()
    tickers = sorted({t.upper() for t in only}) if only else sorted(build_ticker_table(cfg)[0]["ticker"])
    start = date.fromisoformat(cfg["dolthub"]["options_start"])
    raw_dir = data_root / "raw" / SOURCE
    raw_dir.mkdir(parents=True, exist_ok=True)

    years = []
    for year in range(start.year, today.year + 1):
        path = raw_dir / f"{year}.parquet"
        if not _year_done(raw_dir, year, tickers, today):
            lo, hi = max(start, date(year, 1, 1)), min(today, date(year, 12, 31))
            df = fetch_year(cfg, reader, tickers, year, lo, hi, raw_dir, log)
            df.to_parquet(path, index=False)
            (raw_dir / f"{year}.json").write_text(json.dumps({"tickers": tickers}))
            for f in (raw_dir / f"{year}.partial.parquet", raw_dir / f"{year}.partial.json"):
                f.unlink(missing_ok=True)
            log(f"options {year}: {len(df)} rows, {df['act_symbol'].nunique() if len(df) else 0} tickers")
        years.append(path)

    results = {}
    store_root = data_root / "store"
    for t in tickers:
        try:
            stock = store_root / "stocks" / f"{t}.parquet"
            closes = underlying_closes(pd.read_parquet(stock)) if stock.exists() else None

            def batches():
                for p in years:
                    part = pd.read_parquet(p)
                    part = part[part["act_symbol"] == t]
                    if len(part):
                        yield part.rename(columns={"vol": "iv", "call_put": "type"})

            stats = {}
            counts = write_clean(batches(), t, SOURCE, store_root, cfg, closes, stats)
            if not counts:
                results[t] = {"ok": True, "skipped": "no options in DoltHub"}
                log(f"{t}: no options in DoltHub (skipped)")
                continue
            results[t] = {"ok": True, "years": counts, "underlying_joined": closes is not None,
                          "bad_rows_dropped": stats.get("bad_rows", 0)}
            log(f"{t}: {sum(counts.values())} option rows, years {list(counts)}"
                + (f" | dropped {stats['bad_rows']} rows with expiry before the quote date" if stats.get("bad_rows") else "")
                + ("" if closes is not None else " | no stock file yet: underlying_close left null"))
        except Exception as exc:
            results[t] = {"ok": False, "error": str(exc)}
            log(f"{t}: FAILED {exc}")
    return {"results": results}
