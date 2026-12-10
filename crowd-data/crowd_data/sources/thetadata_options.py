"""Source: ThetaData end-of-day options through the Theta Terminal running on emci's PC (free account).

Free tier (checked 2026-12-10, thetadata.net/docs Subscriptions): option EOD only, about one year back,
~20 requests a minute. EOD rows carry the closing NBBO bid and ask (the labels need both), volume and the
traded close, but NO implied volatility: IV is solved here from the mid with Black-Scholes (crowd_data/pricing.py)
against the stock store's raw close, and a contract whose mid can't be matched keeps IV null.

Endpoint (v3 terminal): http://127.0.0.1:25503/v3/option/history/eod with symbol, expiration=*, start_date,
end_date (YYYYMMDD), max_dte, strike_range, format=csv. Written to store/options/thetadata_options/, which
models read only once "thetadata_options" is added to options_schema_source_priority (that is the dial).
"""
from __future__ import annotations

import io
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from ..clean_options import underlying_closes, write_clean
from ..pricing import implied_vol

SOURCE = "thetadata_options"
CsvGetter = Callable[[str, dict], str]


def http_csv(cfg: dict) -> CsvGetter:
    import requests
    T = cfg["thetadata"]

    def get(url: str, params: dict) -> str:
        r = requests.get(url, params=params, timeout=T["timeout_seconds"])
        if r.status_code == 472:                       # ThetaData: "no data" for this request
            return ""
        r.raise_for_status()
        return r.text
    return get


def to_raw(text: str) -> pd.DataFrame:
    """Terminal CSV -> columns write_clean understands (date, expiry, strike, type, bid, ask, volume)."""
    if not text.strip():
        return pd.DataFrame()
    d = pd.read_csv(io.StringIO(text))
    d.columns = [c.lower() for c in d.columns]
    out = pd.DataFrame({"date": pd.to_datetime(d["created"].astype(str).str[:10]),
                        "expiry": pd.to_datetime(d["expiration"].astype(str)),
                        "strike": pd.to_numeric(d["strike"], errors="coerce"),
                        "type": d["right"].astype(str).str.upper().str[0],
                        "bid": pd.to_numeric(d["bid"], errors="coerce"),
                        "ask": pd.to_numeric(d["ask"], errors="coerce"),
                        "volume": pd.to_numeric(d.get("volume"), errors="coerce")})
    return out


def add_iv(raw: pd.DataFrame, closes: pd.Series | None, rate: float) -> pd.DataFrame:
    """IV from the mid (both sides real) and the raw close; null when either is missing or unmatched."""
    raw = raw.copy()
    raw["iv"] = np.nan
    if closes is None or raw.empty:
        return raw
    S = raw["date"].map(closes).to_numpy(dtype="float64")
    ok_q = (raw["bid"] > 0) & (raw["ask"] >= raw["bid"])
    mid = ((raw["bid"] + raw["ask"]) / 2).where(ok_q).to_numpy(dtype="float64")
    T = ((raw["expiry"] - raw["date"]).dt.days / 365).to_numpy(dtype="float64")
    for kind in ("C", "P"):
        m = (raw["type"] == "C" if kind == "C" else raw["type"] == "P").to_numpy()
        raw.loc[m, "iv"] = implied_vol(mid[m], S[m], raw.loc[m, "strike"].to_numpy(dtype="float64"), T[m], kind, rate)
    return raw


def run(cfg: dict, data_root: Path, get: CsvGetter, tickers: list[str] | None = None, today: date | None = None,
        sleep=time.sleep, log=print) -> dict:
    T = cfg["thetadata"]
    tickers = [t.upper() for t in (tickers or T["tickers"])]
    today = today or date.today()
    start = today - timedelta(days=int(T["history_days"]))
    pause = 60.0 / T["max_per_minute"]
    results = {}
    for tk in tickers:
        try:
            parts, d = [], start
            while d <= today:
                e = min(d + timedelta(days=int(T["window_days"]) - 1), today)
                params = {"symbol": tk, "expiration": "*", "start_date": d.strftime("%Y%m%d"),
                          "end_date": e.strftime("%Y%m%d"), "max_dte": T["max_dte"],
                          "strike_range": T["strike_range"], "format": "csv"}
                parts.append(to_raw(get(T["url"], params)))
                sleep(pause)
                d = e + timedelta(days=1)
            raw = pd.concat([p for p in parts if len(p)], ignore_index=True) if any(len(p) for p in parts) \
                else pd.DataFrame()
            if raw.empty:
                results[tk] = {"ok": True, "skipped": True}
                log(f"{tk}: no ThetaData rows (free tier may not cover it)")
                continue
            stock = data_root / "store" / "stocks" / f"{tk}.parquet"
            closes = underlying_closes(pd.read_parquet(stock)) if stock.exists() else None
            raw = add_iv(raw, closes, cfg["move_model"]["rate"])
            rp = data_root / "raw" / SOURCE / f"{tk}.parquet"
            rp.parent.mkdir(parents=True, exist_ok=True)
            raw.to_parquet(rp, index=False)                      # raw kept as pulled (+ solved IV)
            counts = write_clean([raw], tk, SOURCE, data_root / "store", cfg, closes, stats={})
            results[tk] = {"ok": True, "years": counts, "last": str(raw["date"].max().date())}
            log(f"{tk}: {len(raw)} rows, last {raw['date'].max().date()}, IV solved for "
                f"{raw['iv'].notna().mean():.0%}")
        except Exception as exc:
            results[tk] = {"ok": False, "error": str(exc)}
            log(f"{tk}: FAILED {exc}")
    return {"results": results}
