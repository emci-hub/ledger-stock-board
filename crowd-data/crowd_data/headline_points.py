"""Each stock's OWN recent headlines for the site (emci 2026-12-19): dated points on the Stock chart, a News line on Today, dots on the Calendar grid.
Source: the Finnhub company-news cache already on the PC (store/talk/finnhub_news/<T>.parquet, pulled inside Finnhub's free limits; nothing new is pulled here).
Only headlines that name the company (same whole-word alias rule as the live reader), one row per story (near-identical wordings collapse), newest first, capped.
A headline published after the 4 PM ET close lands on the next weekday (that is the session that can react to it). $0, display only, no direction."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import league_live as LL

MAX_PER_TICKER = 40
DAYS = 45
TITLE_CHARS = 140


def _land_date(ts: pd.Timestamp) -> str:
    """Trading day a headline can first move the stock: same day before 4 PM ET on a weekday, else the next weekday."""
    et = ts.tz_convert("America/New_York")
    d = et.normalize().tz_localize(None)
    if et.weekday() >= 5 or et.hour >= 16:
        d = d + pd.offsets.BDay(1)
    return str(d.date())


def _key(h: str) -> str:
    return "".join(ch for ch in str(h).lower() if ch.isalnum())[:60]


def load(root: Path, cfg: dict, tickers: list[str], now: pd.Timestamp | None = None) -> dict:
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    al = LL.aliases(Path(root), cfg) or {}                      # no alias map: only the written ticker symbol counts (never let every headline through)
    wt = set(cfg["league"]["anchor"]["live"].get("word_tickers", []))
    out: dict[str, list[dict]] = {}
    for t in tickers:
        p = Path(root) / "store" / "talk" / "finnhub_news" / f"{t}.parquet"
        if not p.exists():
            continue
        df = pd.read_parquet(p)
        if df.empty:
            continue
        df = df.assign(time=pd.to_datetime(df["time"], utc=True)).sort_values("time", ascending=False)
        df = df[df["time"] >= now - pd.Timedelta(days=DAYS)]
        seen, rows = set(), []
        for r in df.itertuples():
            h = str(r.headline or "").strip()
            if not h or not LL.relevance(t, h, al, wt):
                continue
            k = _key(h)
            if k in seen:
                continue
            seen.add(k)
            rows.append({"date": _land_date(r.time), "published": r.time.tz_convert("America/Edmonton").strftime("%Y-%m-%d %H:%M"), "title": h[:TITLE_CHARS],
                         "source": str(r.source or "")[:40], "url": str(r.url or "")[:300] if str(r.url or "").startswith("https://") else ""})
            if len(rows) >= MAX_PER_TICKER:
                break
        if rows:
            out[t] = rows
    return out
