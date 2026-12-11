"""Talk and crowd-feeling sources (emci 2026-12-11), all free, all behind dials, all rate-limited. Standing rule: limits checked before the first pull.
  Finnhub (free key, env FINNHUB_API_KEY): company news headlines (~1 year history) = "talk"; recommendation trends = analyst Buy % (probe first: if the
    free key is refused the row stays RED). Limit used: 30/min (Finnhub free is 60/min).
  ApeWisdom (public JSON, no key stated): forward-only daily snapshot of Reddit mentions; one pull a day, max 6 calls.
  NOT built: StockTwits (its terms bar automated access without written authorization); MarketAux (free plan listed at 25 requests/day and
  3 articles per request: too small for the AI tickers); Yahoo RSS (skipped).
Nothing here is imputed: no data means a missing flag downstream."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["talk_sources"]


class Limiter:
    def __init__(self, per_minute: float, clock=time.monotonic, sleep=time.sleep):
        self.gap, self.clock, self.sleep, self.last = 60.0 / per_minute, clock, sleep, None

    def wait(self):
        now = self.clock()
        if self.last is not None and now - self.last < self.gap:
            self.sleep(self.gap - (now - self.last))
        self.last = self.clock()


def _dir(root: Path, name: str) -> Path:
    d = root / "store" / "talk" / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def finnhub_news(root: Path, ticker: str, start: str, end: str, get, limiter: Limiter) -> int:
    """Cache headlines for one ticker (merge + dedupe by url). Returns rows added. `get(path, params)` returns (status, json)."""
    limiter.wait()
    status, js = get("/company-news", {"symbol": ticker, "from": start, "to": end})
    if status != 200 or not isinstance(js, list):
        raise RuntimeError(f"finnhub company-news {ticker}: HTTP {status}")
    p = _dir(root, "finnhub_news") / f"{ticker}.parquet"
    new = pd.DataFrame([{"ticker": ticker, "time": pd.to_datetime(x.get("datetime"), unit="s", utc=True), "headline": x.get("headline"),
                         "source": x.get("source"), "url": x.get("url")} for x in js if x.get("datetime")])
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["ticker", "time", "headline", "source", "url"])
    out = pd.concat([old, new], ignore_index=True).drop_duplicates(subset=["url"]).sort_values("time") if len(new) else old
    out.to_parquet(p, index=False)
    return len(out) - len(old)


def finnhub_news_range(root: Path, ticker: str, start: str, end: str, get, limiter: Limiter,
                       window_days: int = 7, cap: int = 240, min_days: int = 1) -> int:
    """Walk [start, end] in small date windows (Finnhub returns only ~250 newest articles per call, so one year-long call keeps only the last days).
    A window that returns >= `cap` rows is split in half until it is `min_days` wide. Newest window first; merge + dedupe by url. Returns rows added."""
    added = 0
    lo, hi = pd.Timestamp(start), pd.Timestamp(end)
    todo = []
    cur = hi
    while cur >= lo:
        w0 = max(lo, cur - pd.Timedelta(days=window_days - 1))
        todo.append((w0, cur))
        cur = w0 - pd.Timedelta(days=1)
    while todo:
        a, b = todo.pop(0)
        limiter.wait()
        status, js = get("/company-news", {"symbol": ticker, "from": str(a.date()), "to": str(b.date())})
        if status != 200 or not isinstance(js, list):
            raise RuntimeError(f"finnhub company-news {ticker}: HTTP {status}")
        if len(js) >= cap and (b - a).days + 1 > min_days:
            mid = (a + (b - a) / 2).normalize()
            todo = [(mid + pd.Timedelta(days=1), b), (a, mid)] + todo
            continue
        added += _store_news(root, ticker, js)
    return added


def _store_news(root: Path, ticker: str, js: list) -> int:
    p = _dir(root, "finnhub_news") / f"{ticker}.parquet"
    new = pd.DataFrame([{"ticker": ticker, "time": pd.to_datetime(x.get("datetime"), unit="s", utc=True), "headline": x.get("headline"),
                         "source": x.get("source"), "url": x.get("url")} for x in js if x.get("datetime")])
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["ticker", "time", "headline", "source", "url"])
    out = pd.concat([old, new], ignore_index=True).drop_duplicates(subset=["url"]).sort_values("time") if len(new) else old
    out.to_parquet(p, index=False)
    return len(out) - len(old)


def finnhub_reco(root: Path, ticker: str, get, limiter: Limiter) -> int:
    limiter.wait()
    status, js = get("/stock/recommendation", {"symbol": ticker})
    if status != 200 or not isinstance(js, list):
        raise RuntimeError(f"finnhub recommendation {ticker}: HTTP {status}")
    df = pd.DataFrame(js)
    if df.empty:
        return 0
    df["period"] = pd.to_datetime(df["period"])
    df["ticker"] = ticker
    df.to_parquet(_dir(root, "finnhub_reco") / f"{ticker}.parquet", index=False)
    return len(df)


def probe(get, limiter: Limiter, ticker: str = "NVDA") -> dict:
    """One call per endpoint to see what the free key allows. Records HTTP status only (never the key)."""
    out = {}
    for name, path, params in (("company_news", "/company-news", {"symbol": ticker, "from": "2026-12-01", "to": "2026-12-10"}),
                               ("recommendation_trends", "/stock/recommendation", {"symbol": ticker})):
        limiter.wait()
        status, js = get(path, params)
        out[name] = {"http": status, "rows": len(js) if isinstance(js, list) else None, "free": status == 200}
    return out


def apewisdom_snapshot(root: Path, tickers: set[str], get, limiter: Limiter, day: str, pages: int) -> int:
    """Forward-only: one snapshot per day (skip if today's exists). Keeps only our tickers. Returns rows saved."""
    p = _dir(root, "apewisdom") / f"{day}.parquet"
    if p.exists():
        return 0
    rows = []
    for page in range(1, pages + 1):
        limiter.wait()
        status, js = get(f"/filter/all-stocks/page/{page}", {})
        if status != 200 or not isinstance(js, dict):
            raise RuntimeError(f"apewisdom page {page}: HTTP {status}")
        rows += [r for r in js.get("results", []) if r.get("ticker") in tickers]
        if page >= int(js.get("pages") or 1):
            break
    df = pd.DataFrame(rows)
    df.insert(0, "day", pd.Timestamp(day))
    df.to_parquet(p, index=False)
    return len(df)


# ---- features (no look-ahead; missing stays missing) ----
def talk_features(dates: pd.DatetimeIndex, news: pd.DataFrame | None, filed: pd.DatetimeIndex | None, reco: pd.DataFrame | None,
                  window: int = 3, reco_lag_days: int = 31) -> pd.DataFrame:
    """Per session: headlines in the last `window` sessions; talk_only = headlines on days with no SEC filing that day or the day before
    (paper-vs-talk: talk without a document); analyst Buy % from the latest recommendation period at least `reco_lag_days` old."""
    n = len(dates)
    out = pd.DataFrame({"talk_missing": np.ones(n), "talk_n": np.zeros(n), "talk_only": np.zeros(n), "buy_pct": np.zeros(n), "reco_missing": np.ones(n)}, index=dates)
    if news is not None and len(news):
        t = pd.to_datetime(news["time"], utc=True).dt.tz_convert("America/New_York").dt.normalize().dt.tz_localize(None)
        per = t.value_counts().reindex(dates, fill_value=0).astype(float)
        have = (dates >= t.min()) & (dates <= t.max() + pd.Timedelta(days=1))          # only where the headline cache actually reaches
        fset = set(pd.DatetimeIndex(filed).normalize()) if filed is not None and len(filed) else set()
        nof = pd.Series([0.0 if (d in fset or (d - pd.Timedelta(days=1)) in fset) else v for d, v in zip(dates, per)], index=dates)
        out["talk_n"] = per.rolling(window, min_periods=1).sum().to_numpy()
        out["talk_only"] = nof.rolling(window, min_periods=1).sum().to_numpy()
        out["talk_missing"] = (~have).astype(float)
        out.loc[~have, ["talk_n", "talk_only"]] = 0.0
    if reco is not None and len(reco):
        r = reco.assign(period=pd.to_datetime(reco["period"]) + pd.Timedelta(days=reco_lag_days)).sort_values("period")
        tot = (r[["strongBuy", "buy", "hold", "sell", "strongSell"]].sum(axis=1)).replace(0, np.nan)
        r["buy_pct"] = (r["strongBuy"] + r["buy"]) / tot
        m = pd.merge_asof(pd.DataFrame({"date": dates}), r[["period", "buy_pct"]].dropna(), left_on="date", right_on="period", direction="backward")
        out["buy_pct"] = m["buy_pct"].fillna(0.0).to_numpy()
        out["reco_missing"] = m["buy_pct"].isna().astype(float).to_numpy()
    return out
