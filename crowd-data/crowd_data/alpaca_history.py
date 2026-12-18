"""Alpaca (Benzinga) news history PILOT (emci 2026-12-17): 4 tickers x 1 year, headlines only, free data plan, private research use.
Writes to its OWN folder (store/talk/alpaca_history_pilot), never the live news store, so no table or model changes until emci says so.
Rate: config league.alpaca_history.per_minute (100 of the 200 a minute the free plan allows). Licence for redistribution is UNVERIFIED: nothing here is shown on the site.
Also probes whether free keys still return 2015-era history (1 call), and reports calls, minutes and MB so the full pull can be sized first."""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["league"]["alpaca_history"]


def probe_2015(get_json, base: str, ticker: str = "NVDA") -> dict:
    """One call: the oldest article for a ticker in 2015. Says whether the free keys still serve history that far back."""
    js = get_json(f"{base}?symbols={ticker}&start=2015-01-01T00:00:00Z&end=2015-12-31T23:59:59Z&limit=1&sort=asc") or {}
    items = js.get("news", [])
    return {"ticker": ticker, "returns_2015": bool(items), "first_created_at": items[0].get("created_at") if items else None}


def pull_year(get_json, base: str, ticker: str, start: str, end: str, per_minute: float, max_pages: int, sleep=time.sleep, clock=time.monotonic) -> tuple[pd.DataFrame, int]:
    gap, last, calls, token, rows = 60.0 / per_minute, None, 0, None, []
    for _ in range(max_pages):
        if last is not None and clock() - last < gap:
            sleep(gap - (clock() - last))
        last = clock()
        url = f"{base}?symbols={ticker}&start={start}T00:00:00Z&end={end}T23:59:59Z&limit=50&sort=asc" + (f"&page_token={token}" if token else "")
        js = get_json(url) or {}
        calls += 1
        for a in js.get("news", []):
            rows.append({"ticker": ticker, "time": pd.Timestamp(a.get("created_at")).tz_convert("UTC") if pd.Timestamp(a.get("created_at")).tzinfo else pd.Timestamp(a.get("created_at")).tz_localize("UTC"),
                         "headline": a.get("headline", ""), "source": "Benzinga (Alpaca)", "url": a.get("url") or f"alpaca:{a.get('id')}", "id": a.get("id")})
        token = js.get("next_page_token")
        if not token:
            break
    df = pd.DataFrame(rows, columns=["ticker", "time", "headline", "source", "url", "id"])
    return df.drop_duplicates(subset=["id"]) if len(df) else df, calls


def run(root: Path, cfg: dict, get_json, sleep=time.sleep, clock=time.monotonic) -> dict:
    S = settings(cfg)
    base = cfg["league"]["anchor"]["live"]["alpaca_rest"]
    t0 = clock()
    out_dir = Path(root) / S["out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {"probe_2015": probe_2015(get_json, base), "tickers": {}, "calls": 1}
    for t in S["tickers"]:
        df, calls = pull_year(get_json, base, t, S["start"], S["end"], float(S["per_minute"]), int(S["max_pages_per_ticker"]), sleep, clock)
        res["calls"] += calls
        if len(df):
            df.to_parquet(out_dir / f"{t}.parquet", index=False)
        by_month = df.groupby(df["time"].dt.strftime("%Y-%m")).size().to_dict() if len(df) else {}
        res["tickers"][t] = {"articles": len(df), "calls": calls, "first": str(df["time"].min()) if len(df) else None, "last": str(df["time"].max()) if len(df) else None,
                             "months_with_articles": len(by_month), "hit_page_cap": calls >= int(S["max_pages_per_ticker"])}
    res["minutes"] = round((clock() - t0) / 60, 1)
    res["mb_on_disk"] = round(sum(f.stat().st_size for f in out_dir.glob("*.parquet")) / 1e6, 2)
    n_days = (pd.Timestamp(S["end"]) - pd.Timestamp(S["start"])).days + 1
    arts = sum(v["articles"] for v in res["tickers"].values())
    res["sizing"] = {"articles_per_ticker_year": round(arts / max(len(S["tickers"]), 1) * 365 / n_days), "note": "full pull = names x years x this rate; run it only after emci sees these numbers"}
    res["md"] = report_md(res, S)
    return res


def report_md(res: dict, S: dict) -> str:
    p = res["probe_2015"]
    out = ["# Alpaca news history pilot (separate folder, headlines only, no table changed)", "",
           f"- 2015 probe ({p['ticker']}): {'YES, free keys still return 2015 history; first article ' + str(p['first_created_at']) if p['returns_2015'] else 'NO articles returned for 2015 (history may be shorter than advertised)'}",
           f"- window {S['start']} to {S['end']}, {res['calls']} calls at {S['per_minute']}/min (plan allows 200), {res['minutes']} min, {res['mb_on_disk']} MB on disk",
           f"- sizing: about {res['sizing']['articles_per_ticker_year']} articles per name-year. {res['sizing']['note']}", "",
           "| ticker | articles | months with articles | first | last | calls | hit page cap |", "|---|---|---|---|---|---|---|"]
    out += [f"| {t} | {v['articles']} | {v['months_with_articles']} | {v['first']} | {v['last']} | {v['calls']} | {v['hit_page_cap']} |" for t, v in res["tickers"].items()]
    out += ["", "Licence for use beyond private research is UNVERIFIED. Nothing from this pilot is shown on the site or fed to a model."]
    return "\n".join(out)
