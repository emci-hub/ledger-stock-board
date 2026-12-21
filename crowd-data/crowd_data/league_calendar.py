"""Forward earnings calendar: free Finnhub /calendar/earnings (one call a run, well inside the free limit) + the typed manual stopgap.
No key = no pull. Hearings, letters and lock-ups stay manual until a free source exists. Stored rows are facts with a source column; nothing is guessed."""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

TIMING = {"bmo": "before bell", "amc": "after bell", "dmh": "intraday"}


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["calendar"]


def parse(js: dict | list, keep: set[str]) -> pd.DataFrame:
    rows = (js or {}).get("earningsCalendar", []) if isinstance(js, dict) else []
    out = [{"ticker": r["symbol"], "date": pd.Timestamp(r["date"]), "timing": TIMING.get(r.get("hour"), "unknown"), "source": "finnhub"}
           for r in rows if r.get("symbol") in keep and r.get("date")]
    return pd.DataFrame(out, columns=["ticker", "date", "timing", "source"])


def _window(get, keep: set[str], start: pd.Timestamp, end: pd.Timestamp, cap: int) -> tuple[int, pd.DataFrame]:
    """One request for [start, end]. Finnhub answers at most `cap` rows and then silently returns the far end of the window, so a full page is split in half and asked again."""
    status, js = get("/calendar/earnings", {"from": str(start.date()), "to": str(end.date())})
    if status != 200:
        return status, parse(None, keep)
    rows = len((js or {}).get("earningsCalendar", [])) if isinstance(js, dict) else 0
    if rows >= cap and end > start:
        mid = start + (end - start) // 2
        s1, a = _window(get, keep, start, mid, cap)
        s2, b = _window(get, keep, mid + pd.Timedelta(days=1), end, cap)
        return (s1 if s1 != 200 else s2), pd.concat([a, b], ignore_index=True)
    return 200, parse(js, keep)


def fetch(root: Path, cfg: dict, get, keep: set[str], today: pd.Timestamp) -> tuple[int, int]:
    """Whole window in one request when it fits under Finnhub's page cap, else split until each piece fits. Returns (http status, rows kept). Merges into the stored file (newest wins per ticker-date)."""
    S = settings(cfg)
    status, new = _window(get, keep, today, today + pd.Timedelta(days=int(S["days_ahead"])), int(S.get("page_cap", 1500)))
    if status != 200:
        return status, 0
    end = today + pd.Timedelta(days=int(S["days_ahead"]))
    for sym in sorted(keep - set(new["ticker"])):          # the bulk feed leaves out some foreign and Canadian filers (TSM, ASML, CLS): ask for those one by one
        st, js = get("/calendar/earnings", {"from": str(today.date()), "to": str(end.date()), "symbol": sym})
        if st == 200:
            new = pd.concat([new, parse(js, {sym})], ignore_index=True)
    p = root / S["store"]
    p.parent.mkdir(parents=True, exist_ok=True)
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=new.columns)
    out = pd.concat([old, new], ignore_index=True).drop_duplicates(["ticker", "date"], keep="last").sort_values(["date", "ticker"])
    out.to_parquet(p, index=False)
    return status, len(new)


def upcoming(root: Path, cfg: dict, keep: set[str], today: pd.Timestamp, days: int | None = None) -> pd.DataFrame:
    """Stored Finnhub dates in [today, today+days] plus the manual list; a manual row replaces a stored row for the same ticker-date."""
    S = settings(cfg)
    days = int(days if days is not None else S["days_ahead"])
    p = root / S["store"]
    f = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["ticker", "date", "timing", "source"])
    f = f[(f["ticker"].isin(keep)) & (pd.to_datetime(f["date"]) >= today) & (pd.to_datetime(f["date"]) <= today + pd.Timedelta(days=days))]
    man = pd.DataFrame([{"ticker": m["ticker"], "date": pd.Timestamp(m["date"]), "timing": m["timing"], "source": "manual", "sign": float(m["sign"]), "note": m.get("note", "")}
                        for m in cfg["league"]["anchor"]["pillars"].get("manual_anchors", []) or [] if pd.Timestamp(m["date"]) >= today])
    f = f.assign(sign=0.0, note="earnings (binary, direction unknown)")
    allr = pd.concat([x for x in (f, man) if len(x)], ignore_index=True) if (len(f) or len(man)) else f
    return allr.drop_duplicates(["ticker", "date"], keep="last").sort_values(["date", "ticker"]).reset_index(drop=True)


def cli(root: Path, cfg: dict) -> int:
    key = os.environ.get(cfg["driver_lab"]["talk_sources"]["finnhub"]["key_env"], "")
    if not key:
        print("no FINNHUB_API_KEY: nothing fetched (the typed manual calendar still works)")
        return 2
    import requests
    F = cfg["driver_lab"]["talk_sources"]["finnhub"]
    def get(path, params):
        r = requests.get(F["base"] + path, params={**params, "token": key}, headers={"User-Agent": "Ledger research (personal, non-commercial)"}, timeout=60)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None
    from . import universe as UNI
    status, n = fetch(root, cfg, get, UNI.shown(cfg) | set(cfg["league"]["anchor"]["pillars"]["named"]), pd.Timestamp.today().normalize())
    print(f"finnhub earnings calendar: HTTP {status}, {n} rows kept for shown names" + ("" if status == 200 else " (not available on this key: the manual calendar stays the source)"))
    return 0 if status == 200 else 3
