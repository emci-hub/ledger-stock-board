"""Source: DoltHub post-no-preference/stocks (raw daily OHLCV + split and dividend tables).

Writes <data_root>/store/stocks/<TICKER>.parquet with raw and adjusted columns.
Raw query results are also kept untouched in <data_root>/raw/dolthub_stocks/<TICKER>/{ohlcv,split,dividend}.parquet.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..adjust import adjust
from ..dolthub import Dolt, JsonGetter
from ..tickers import build_ticker_table

SOURCE = "dolthub_stocks"


def fetch_ticker(dolt: Dolt, ticker: str, start: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    ohlcv = pd.DataFrame(dolt.paged_by_date("ohlcv", ticker, start))
    splits = pd.DataFrame(dolt.all_for("split", ticker), columns=["act_symbol", "ex_date", "to_factor", "for_factor"])
    divs = pd.DataFrame(dolt.all_for("dividend", ticker), columns=["act_symbol", "ex_date", "amount"])
    return ohlcv, splits, divs


def run(cfg: dict, data_root: Path, get: JsonGetter, only: list[str] | None = None, log=print,
        sleep=None) -> dict:
    tickers = [t.upper() for t in only] if only else list(build_ticker_table(cfg)[0]["ticker"])
    kwargs = {"sleep": sleep} if sleep else {}
    dolt = Dolt(cfg, cfg["dolthub"]["stocks_repo"], get, **kwargs)
    start = cfg["training"]["stock_history_start"]
    out_dir = data_root / "store" / "stocks"
    raw_dir = data_root / "raw" / SOURCE
    out_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    for t in tickers:
        try:
            ohlcv, splits, divs = fetch_ticker(dolt, t, start)
            if ohlcv.empty:
                results[t] = {"ok": False, "error": "no rows in DoltHub stocks"}
                log(f"{t}: no stock data in DoltHub")
                continue
            rd = raw_dir / t
            rd.mkdir(parents=True, exist_ok=True)
            ohlcv.to_parquet(rd / "ohlcv.parquet", index=False)
            splits.to_parquet(rd / "split.parquet", index=False)
            divs.to_parquet(rd / "dividend.parquet", index=False)
            df, notes = adjust(ohlcv, splits, divs)
            df.insert(1, "ticker", t)
            df = df.drop(columns=["act_symbol"], errors="ignore")
            df["source"] = SOURCE
            df.to_parquet(out_dir / f"{t}.parquet", index=False)
            results[t] = {"ok": True, "rows": len(df), "first": str(df["date"].min().date()),
                          "last": str(df["date"].max().date()), "notes": notes}
            log(f"{t}: {len(df)} days {results[t]['first']} to {results[t]['last']}"
                + (f" | {'; '.join(notes)}" if notes else ""))
        except Exception as exc:
            results[t] = {"ok": False, "error": str(exc)}
            log(f"{t}: FAILED {exc}")
    return {"results": results, "api_calls": dolt.calls}
