"""Source: DoltHub post-no-preference/stocks (raw daily OHLCV + split and dividend tables).

Downloads every requested ticker together, one date window at a time (the table is keyed by date).
Raw results are kept per year in <data_root>/raw/dolthub_stocks/ohlcv_<year>.parquet with a sidecar
listing the tickers asked for, so a re-run skips finished past years. While a year is downloading, a
checkpoint (ohlcv_<year>.partial.parquet + .partial.json) is saved after every window, so a stopped
run picks up at the last finished week instead of restarting the year. Clean output:
<data_root>/store/stocks/<TICKER>.parquet with raw and adjusted columns.
"""
from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from ..adjust import VENDOR_BASIS, adjust, apply_spinoffs
from ..dolthub import Dolt, JsonGetter, use_local_windows
from ..tickers import build_ticker_table

SOURCE = "dolthub_stocks"
OHLCV_COLS = ["date", "act_symbol", "open", "high", "low", "close", "volume"]


def _year_done(raw_dir: Path, year: int, tickers: list[str], today: date) -> bool:
    side = raw_dir / f"ohlcv_{year}.json"
    if year >= today.year or not side.exists() or not (raw_dir / f"ohlcv_{year}.parquet").exists():
        return False
    return set(tickers) <= set(json.loads(side.read_text())["tickers"])


def _load_partial(raw_dir: Path, year: int, tickers: list[str]) -> tuple[list[dict], date | None]:
    side = raw_dir / f"ohlcv_{year}.partial.json"
    data = raw_dir / f"ohlcv_{year}.partial.parquet"
    if not side.exists() or not data.exists():
        return [], None
    meta = json.loads(side.read_text())
    if not set(tickers) <= set(meta["tickers"]):
        return [], None
    return pd.read_parquet(data).to_dict("records"), date.fromisoformat(meta["through"])


def _save_partial(raw_dir: Path, year: int, tickers: list[str], rows: list[dict], through: date) -> None:
    data = raw_dir / f"ohlcv_{year}.partial.parquet"
    tmp = data.with_suffix(".tmp")
    pd.DataFrame(rows, columns=OHLCV_COLS).to_parquet(tmp, index=False)
    tmp.replace(data)
    (raw_dir / f"ohlcv_{year}.partial.json").write_text(
        json.dumps({"tickers": sorted(tickers), "through": through.isoformat()}))


def fetch_ohlcv(dolt: Dolt, tickers: list[str], start: date, today: date, raw_dir: Path, log) -> pd.DataFrame:
    raw_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for year in range(start.year, today.year + 1):
        path = raw_dir / f"ohlcv_{year}.parquet"
        if _year_done(raw_dir, year, tickers, today):
            frames.append(pd.read_parquet(path))
            continue
        lo, hi = max(start, date(year, 1, 1)), min(today, date(year, 12, 31))
        rows, through = _load_partial(raw_dir, year, tickers)
        if through:
            log(f"ohlcv {year}: resuming after {through} ({len(rows)} rows already saved)")
            lo = through + timedelta(days=1)
        t0 = time.monotonic()

        def progress(stop: date, got: list[dict], rows=rows) -> None:
            rows += got
            _save_partial(raw_dir, year, tickers, rows, stop)
            log(f"  ohlcv {year} through {stop}: {len(rows)} rows, {dolt.calls} requests, "
                f"{time.strftime('%H:%M:%S')} ({time.monotonic() - t0:.0f}s this year)")

        if lo <= hi:
            dolt.range("ohlcv", tickers, lo, hi, progress=progress)
        df = pd.DataFrame(rows, columns=OHLCV_COLS)
        df.to_parquet(path, index=False)
        (raw_dir / f"ohlcv_{year}.json").write_text(json.dumps({"tickers": sorted(tickers)}))
        for f in (raw_dir / f"ohlcv_{year}.partial.parquet", raw_dir / f"ohlcv_{year}.partial.json"):
            f.unlink(missing_ok=True)
        log(f"ohlcv {year}: {len(df)} rows, {df['act_symbol'].nunique()} tickers")
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    return out[out["act_symbol"].isin(tickers)]


def _atomic_parquet(df: pd.DataFrame, path: Path) -> None:
    """Write to a temp file then swap it in, so two downloads running at once never leave a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{SOURCE}.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def backup_path(data_root: Path, source: str, t: str) -> Path:
    return data_root / "store" / "stocks_backup" / source / f"{t}.parquet"


def main_is_primary(out_dir: Path, t: str, primary: str) -> bool:
    p = out_dir / f"{t}.parquet"
    if not p.exists():
        return False
    try:
        return (pd.read_parquet(p, columns=["source"])["source"] == primary).all()
    except Exception:
        return False


def write_ticker(t: str, rows: pd.DataFrame, splits: pd.DataFrame, divs: pd.DataFrame, out_dir: Path, source: str,
                 log, extra_paths: list[Path] = (), main: bool = True, cfg: dict | None = None,
                 factors: pd.DataFrame | None = None, factor_notes: list[str] = ()) -> dict:
    """Raw daily rows (date, act_symbol, open, high, low, close, volume) -> store/stocks/<t>.parquet with adj_* columns.
    main=False writes only extra_paths (a backup copy that never replaces the primary source).
    cfg: turns on split checking against prices and the per-ticker history start (config `adjust`).
    factors: the vendor's own split/dividend factors (Twelve Data); then the tables are not used."""
    try:
        if rows.empty:
            log(f"{t}: no stock data from {source}")
            return {"ok": False, "error": f"no rows from {source}"}
        rows = rows.assign(date=pd.to_datetime(rows["date"])).drop_duplicates("date", keep="last").sort_values("date")
        a = (cfg or {}).get("adjust", {})
        first = a.get("history_start_overrides", {}).get(t)
        if first:                                   # earlier rows are a different company under this ticker
            rows = rows[rows["date"] >= pd.Timestamp(first)]
            if rows.empty:
                return {"ok": False, "error": f"no rows after {first}"}
        if factors is not None:
            df, notes = adjust(rows, None, None, factors=factors)
            notes = list(factor_notes) + notes
        else:
            df, notes = adjust(rows, splits[splits["act_symbol"] == t], divs[divs["act_symbol"] == t],
                               tolerance_pct=a.get("split_gap_tolerance_pct"))    # one row per day
        df["adjust_basis"] = VENDOR_BASIS if factors is not None else "tables_checked"
        df = df.drop(columns=["act_symbol"], errors="ignore")
        df.insert(1, "ticker", t)
        df["source"] = source
        for p in ([out_dir / f"{t}.parquet"] if main else []) + list(extra_paths):
            _atomic_parquet(df, p)
        res = {"ok": True, "rows": len(df), "first": str(df["date"].min().date()), "last": str(df["date"].max().date()),
               "notes": notes}
        log(f"{t}: {len(df)} days {res['first']} to {res['last']}" + ("" if main else " (backup copy)")
            + (f" | {'; '.join(notes)}" if notes else ""))
        return res
    except Exception as exc:
        log(f"{t}: FAILED {exc}")
        return {"ok": False, "error": str(exc)}


def corporate_actions(dolt: Dolt, tickers: list[str], raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    splits = pd.DataFrame(dolt.small_table("split", tickers), columns=["act_symbol", "ex_date", "to_factor", "for_factor"])
    divs = pd.DataFrame(dolt.small_table("dividend", tickers), columns=["act_symbol", "ex_date", "amount"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    splits.to_parquet(raw_dir / "split.parquet", index=False)
    divs.to_parquet(raw_dir / "dividend.parquet", index=False)
    return splits, divs


def run(cfg: dict, data_root: Path, get: JsonGetter, only: list[str] | None = None, log=print,
        sleep=None, today: date | None = None) -> dict:
    today = today or date.today()
    tickers = sorted({t.upper() for t in only}) if only else sorted(build_ticker_table(cfg)[0]["ticker"])
    dolt = Dolt(cfg, cfg["dolthub"]["stocks_repo"], get, **({"sleep": sleep} if sleep else {}))
    if getattr(get, "local", False):
        use_local_windows(dolt)
    start = date.fromisoformat(cfg["training"]["stock_history_start"])
    raw_dir = data_root / "raw" / SOURCE
    out_dir = data_root / "store" / "stocks"
    out_dir.mkdir(parents=True, exist_ok=True)

    ohlcv = fetch_ohlcv(dolt, tickers, start, today, raw_dir, log)
    splits, divs = corporate_actions(dolt, tickers, raw_dir)

    # DoltHub always keeps its own backup copy (for the cross-check). It fills the main store only where the
    # primary source (config stocks_primary) hasn't written that ticker, so running both at once is safe.
    primary = cfg.get("stocks_primary", SOURCE)
    results = {t: write_ticker(t, ohlcv[ohlcv["act_symbol"] == t], splits, divs, out_dir, SOURCE, log,
                               extra_paths=[backup_path(data_root, SOURCE, t)],
                               main=primary == SOURCE or not main_is_primary(out_dir, t, primary), cfg=cfg)
               for t in tickers}
    if primary == SOURCE:
        apply_spinoffs(out_dir, cfg["adjust"].get("spinoffs"), cfg["adjust"]["spinoff_search_days"], log)
    return {"results": results, "api_calls": dolt.calls}
