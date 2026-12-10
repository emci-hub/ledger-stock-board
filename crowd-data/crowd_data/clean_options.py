"""Turn a raw options file into the clean schema, in batches, written one Parquet file per year.

Store layout: <data_root>/store/options/<source>/<TICKER>/<year>.parquet
Sources are kept in separate folders so two sources never overwrite each other;
config `options_schema_source_priority` decides which one a reader uses.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .schema import OPTIONS_COLUMNS, conform, to_clean, validate

_PA_TYPES = {
    "datetime64[ns]": pa.timestamp("ns"),
    "string": pa.string(),
    "float64": pa.float64(),
    "Int64": pa.int64(),
}
ARROW_SCHEMA = pa.schema([(c, _PA_TYPES[t]) for c, t in OPTIONS_COLUMNS.items()])

# Raw column name -> clean column name. Covers the lambdaclass files (philippdubach's original layout).
RAW_ALIASES = {
    "symbol": "ticker", "underlying": "ticker", "underlying_symbol": "ticker",
    "expiration": "expiry", "expiration_date": "expiry", "exdate": "expiry",
    "quote_date": "date", "trade_date": "date",
    "implied_volatility": "iv", "impliedvolatility": "iv",
    "option_type": "type", "call_put": "type", "right": "type",
    "openinterest": "open_interest", "oi": "open_interest",
    "act_symbol": "ticker",
    "strike_price": "strike",
}
NEEDED = ("date", "expiry", "strike", "type", "bid", "ask")


def rename_raw(df: pd.DataFrame) -> pd.DataFrame:
    cols = {c: RAW_ALIASES.get(c.lower(), c.lower()) for c in df.columns}
    out = df.rename(columns=cols)
    missing = [c for c in NEEDED if c not in out.columns]
    if missing:
        raise ValueError(f"raw options file lacks {missing}; columns were {list(df.columns)}")
    return out


def underlying_closes(underlying: pd.DataFrame) -> pd.Series:
    """Raw (unadjusted) daily close by date. Option strikes are unadjusted, so the join uses raw close."""
    u = underlying.rename(columns=str.lower)
    if "close" not in u.columns or "date" not in u.columns:
        raise ValueError(f"underlying file lacks date/close; columns were {list(underlying.columns)}")
    s = pd.Series(pd.to_numeric(u["close"], errors="coerce").values,
                  index=pd.to_datetime(u["date"]).values)
    return s[~s.index.duplicated(keep="last")]


def clean_batch(raw: pd.DataFrame, ticker: str, source: str, closes: pd.Series | None,
                store_start: str, stats: dict | None = None) -> pd.DataFrame:
    """stats (optional): counts rows dropped as impossible (expiry before the quote date) under 'bad_rows'."""
    df = rename_raw(raw)
    df["ticker"] = ticker
    df = df[pd.to_datetime(df["date"]) >= pd.Timestamp(store_start)]
    if closes is not None:
        df["underlying_close"] = pd.to_datetime(df["date"]).map(closes)   # unmatched dates stay null
    clean = to_clean(df, source)
    if stats is not None:
        bad = clean["expiry"] < clean["date"]
        stats["bad_rows"] = stats.get("bad_rows", 0) + int(bad.sum())
        stats["rows"] = stats.get("rows", 0) + len(clean)
        clean = clean[~bad].reset_index(drop=True)
    problems = validate(clean)
    if problems:
        raise ValueError(f"{source} {ticker}: schema problems {problems}")
    return clean


def write_clean(raw_batches, ticker: str, source: str, store_root: Path, cfg: dict,
                closes: pd.Series | None = None, stats: dict | None = None) -> dict:
    """Clean raw DataFrame batches into per-year store files, replacing the previous build
    only once the new one is complete. Returns {year: rows}.
    stats: pass a dict to drop impossible rows (expiry before quote date) instead of failing the ticker; the
    build still fails if they are more than config options_bad_row_max_pct of the rows (then the source is suspect)."""
    out_dir = store_root / "options" / source / ticker.upper()
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_dir / ".building"
    tmp_dir.mkdir(exist_ok=True)
    writers: dict[int, pq.ParquetWriter] = {}
    counts: dict[int, int] = {}
    try:
        for raw in raw_batches:
            clean = clean_batch(raw, ticker.upper(), source, closes, cfg["options_store_start"], stats)
            for year, part in clean.groupby(clean["date"].dt.year):
                if year not in writers:
                    writers[year] = pq.ParquetWriter(tmp_dir / f"{year}.parquet", ARROW_SCHEMA)
                writers[year].write_table(pa.Table.from_pandas(part, schema=ARROW_SCHEMA, preserve_index=False))
                counts[year] = counts.get(year, 0) + len(part)
    finally:
        for w in writers.values():
            w.close()
    if stats and stats.get("rows") and 100 * stats["bad_rows"] / stats["rows"] > cfg["options_bad_row_max_pct"]:
        for f in tmp_dir.glob("*.parquet"):
            f.unlink()
        tmp_dir.rmdir()
        raise ValueError(f"{source} {ticker}: {stats['bad_rows']} of {stats['rows']} rows have expiry before the "
                         f"quote date (> {cfg['options_bad_row_max_pct']}%): source looks broken, store left as it was")
    for old in out_dir.glob("*.parquet"):
        old.unlink()
    for f in tmp_dir.glob("*.parquet"):
        f.replace(out_dir / f.name)
    tmp_dir.rmdir()
    return {int(y): n for y, n in sorted(counts.items())}


def clean_file(raw_path: Path, ticker: str, source: str, store_root: Path, cfg: dict,
               underlying: pd.DataFrame | None = None) -> dict:
    """Clean one raw options Parquet file (read in batches to keep memory low)."""
    closes = underlying_closes(underlying) if underlying is not None else None
    pf = pq.ParquetFile(raw_path)
    batches = (b.to_pandas() for b in pf.iter_batches(batch_size=cfg["clean_batch_rows"]))
    return write_clean(batches, ticker, source, store_root, cfg, closes)


def read_options(store_root: Path, ticker: str, cfg: dict, years: list[int] | None = None) -> pd.DataFrame:
    """Read a ticker's clean options using source priority: for each (date, expiry, strike, type)
    the highest-priority source wins. Lower-priority rows only fill contracts the others lack."""
    frames = []
    for rank, source in enumerate(cfg["options_schema_source_priority"]):
        d = store_root / "options" / source / ticker.upper()
        files = sorted(d.glob("*.parquet")) if d.exists() else []
        if years is not None:
            files = [f for f in files if int(f.stem) in years]
        for f in files:
            part = pd.read_parquet(f)
            part["_rank"] = rank
            frames.append(part)
    if not frames:
        return pd.DataFrame({c: pd.Series(dtype=t) for c, t in OPTIONS_COLUMNS.items()})
    df = pd.concat(frames, ignore_index=True).sort_values("_rank")
    df = df.drop_duplicates(["date", "expiry", "strike", "type"], keep="first")
    df = df.drop(columns="_rank").sort_values(["date", "expiry", "strike", "type"]).reset_index(drop=True)
    return conform(df)


def freshness(store_root: Path, tickers: list[str], max_age_days: int, today=None) -> list[dict]:
    """Newest quote date per (ticker, source) from every options source folder, read or not.
    STALE = older than max_age_days; MISSING = no source has the ticker."""
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    rows = []
    base = store_root / "options"
    for t in tickers:
        found = False
        for src_dir in sorted(p for p in base.glob("*") if p.is_dir()) if base.exists() else []:
            files = sorted((src_dir / t.upper()).glob("*.parquet"))
            if not files:
                continue
            found = True
            last = pd.to_datetime(pd.read_parquet(files[-1], columns=["date"])["date"]).max()
            age = int((today - last).days)
            rows.append({"ticker": t.upper(), "source": src_dir.name, "last": str(last.date()), "age_days": age,
                         "status": "STALE" if age > max_age_days else "ok"})
        if not found:
            rows.append({"ticker": t.upper(), "source": None, "last": None, "age_days": None, "status": "MISSING"})
    return rows
