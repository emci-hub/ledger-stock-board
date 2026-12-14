"""Live news poll (emci 2026-12-14): every few minutes during market hours ask Finnhub only for recent company news, classify each NEW headline with keyword rules (no LLM, $0),
store tier / type / stamp / dose with the record, dose the pillar-linked names, and refresh the timeline in the same cycle. Dial `league.anchor.live.enabled` (default off). Paper only."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd

from . import league_anchor as LA
from . import league_tags as LT
from . import league_tiers as TI


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["live"]


def stamp(types: dict) -> str:
    """good / bad / mixed / wait from the keyword types' signs. No type = untagged (never guessed)."""
    if not types:
        return "untagged"
    signs = {v for v in types.values() if v != 0}
    if not signs:
        return "wait"
    return "mixed" if len(signs) > 1 else ("good" if signs == {1} else "bad")


def classify(ticker: str, headline: str, source: str, url: str, ts: pd.Timestamp, cfg: dict, TR: dict, rules: dict, sessions: pd.DatetimeIndex | None = None) -> dict:
    A = cfg["league"]["anchor"]
    tier, why = TI.tier_of(headline, source, url, TR)
    w = TI.knob_weight(tier, cfg) if A["tiers"].get("apply") else 1.0
    types = {k: int(rules[k][0]) for k in LT.tag_headline(headline, rules)}
    types = LT.cap_types(types, cfg)                                     # one dose per headline: no double count
    st = stamp(types)
    sign = 1 if st == "good" else (-1 if st == "bad" else 0)
    dose = round(sign * float(A["news_tag_dose"]) * w, 4)
    day0 = LT.effective_day(ts, sessions, cfg) if sessions is not None and len(sessions) else None
    return {"tier": tier, "tier_why": why, "trust": w, "types": ",".join(types), "stamp": st, "timing": LT.timing_of(ts, cfg), "day0": None if day0 is None else str(pd.Timestamp(day0).date()),
            "sign": sign, "dose": dose, "binary": st == "wait", "flag_only": bool(st in ("good", "bad") and w == 0)}


def in_hours(now: pd.Timestamp, cfg: dict) -> bool:
    A = cfg["league"]["anchor"]
    et = now.tz_convert(A["market_tz"])
    a, b = settings(cfg)["hours_et"]
    return et.weekday() < 5 and a <= et.strftime("%H:%M") <= b


def _read(p: Path) -> pd.DataFrame:
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def poll(root: Path, cfg: dict, get, limiter, now: pd.Timestamp | None = None, tickers: list[str] | None = None, force: bool = False, update_timeline: bool | None = None) -> dict:
    A = cfg["league"]["anchor"]
    S = settings(cfg)
    now = pd.Timestamp.now(tz="UTC") if now is None else (now if now.tzinfo else now.tz_localize("UTC"))
    if not S.get("enabled"):
        return {"skipped": "league.anchor.live.enabled is off (dial)"}
    if not force and not in_hours(now, cfg):
        return {"skipped": "outside market hours (ET)"}
    out = root / S["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    lock = out / "poll.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < float(S["lock_minutes"]) * 60:
        return {"skipped": "another poll is still running (lock file)"}
    lock.write_text(str(now))
    t_start = time.perf_counter()
    try:
        nd = root / "store" / "talk" / "finnhub_news"
        names = tickers or sorted(p.stem for p in nd.glob("*.parquet"))
        TR, rules = TI.compile_rules(cfg), LT.compile_rules(cfg)
        today = pd.Timestamp(now.tz_convert(A["market_tz"]).date())
        new_rows, errors, calls = [], [], 0
        t_fetch = time.perf_counter()
        for t in names:
            p = nd / f"{t}.parquet"
            old = _read(p)
            last = pd.to_datetime(old["time"], utc=True).max() if len(old) else None
            start = (pd.Timestamp(last.tz_convert(A["market_tz"]).date()) if last is not None else today - pd.Timedelta(days=int(S["backfill_days"]))) - pd.Timedelta(days=0)
            limiter.wait()
            calls += 1
            status, js = get("/company-news", {"symbol": t, "from": str(start.date()), "to": str(today.date())})
            if status != 200 or not isinstance(js, list):
                errors.append(f"{t}: HTTP {status}")
                continue
            have = set(old["url"]) if len(old) else set()
            fresh = [{"ticker": t, "time": pd.to_datetime(x.get("datetime"), unit="s", utc=True), "headline": x.get("headline"), "source": x.get("source"), "url": x.get("url")}
                     for x in js if x.get("datetime") and x.get("url") not in have]
            if fresh:
                nf = pd.DataFrame(fresh)
                pd.concat([old, nf], ignore_index=True).drop_duplicates(subset=["url"]).sort_values("time").to_parquet(p, index=False)
                new_rows.extend(fresh)
        fetch_ms = (time.perf_counter() - t_fetch) * 1000
        t_cls = time.perf_counter()
        cls_rows = []
        bars_cache: dict = {}
        for r in new_rows:
            if r["ticker"] not in bars_cache:
                b = LA._bars(root, r["ticker"])
                bars_cache[r["ticker"]] = None if b is None else b.index
            c = classify(r["ticker"], r["headline"], r["source"], r["url"], r["time"], cfg, TR, rules, bars_cache[r["ticker"]])
            cls_rows.append({**r, **c, "received_at": now, "classified_at": pd.Timestamp.now(tz="UTC"), "age_minutes": round((now - r["time"]).total_seconds() / 60, 1)})
        cls = pd.DataFrame(cls_rows)
        if len(cls):
            old_c = _read(out / "classified.parquet")
            pd.concat([old_c, cls], ignore_index=True).drop_duplicates(subset=["ticker", "url"]).to_parquet(out / "classified.parquet", index=False)
        cls_ms = (time.perf_counter() - t_cls) * 1000
        t_link = time.perf_counter()
        linked = pd.DataFrame()
        wp = root / cfg["league"]["out_dir"] / "pillar_weights.parquet"
        if len(cls) and wp.exists():
            from . import league_prop as LP
            wts = pd.read_parquet(wp)
            pil = set(wts["pillar"].unique())
            a = cls[cls["ticker"].isin(pil) & cls["day0"].notna() & ((cls["sign"] != 0) | cls["binary"])]
            if len(a):
                an = pd.DataFrame({"ticker": a["ticker"], "day0": pd.to_datetime(a["day0"]), "sign": a["sign"].astype(float), "dose": a["dose"].abs().where(~a["binary"], float(A["news_tag_dose"]) * a["trust"])})
                allb = {t: None for t in set(wts["name"])}
                linked = LP.propagate(an, wts, allb)
                if len(linked):
                    linked = linked.assign(received_at=now)
                    pd.concat([_read(out / "linked_dose.parquet"), linked], ignore_index=True).to_parquet(out / "linked_dose.parquet", index=False)
        link_ms = (time.perf_counter() - t_link) * 1000
        tl_ms = None
        do_tl = S.get("timeline_update", True) if update_timeline is None else update_timeline
        if do_tl and len(cls):
            from . import league_morning as LM
            t0 = time.perf_counter()
            LM.cli(root, cfg)
            tl_ms = round((time.perf_counter() - t0) * 1000)
        row = {"started": str(now), "finished": str(pd.Timestamp.now(tz="UTC")), "tickers": len(names), "calls": calls, "new_headlines": len(cls), "linked_dose_rows": int(len(linked)),
               "errors": errors[:10], "n_errors": len(errors), "fetch_ms": round(fetch_ms), "classify_ms": round(cls_ms), "link_ms": round(link_ms), "timeline_ms": tl_ms, "total_ms": round((time.perf_counter() - t_start) * 1000)}
        with open(out / "poll_log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        row["new"] = cls
        row["linked"] = linked
        return row
    finally:
        lock.unlink(missing_ok=True)


def report_md(r: dict, n_show: int = 12) -> str:
    if r.get("skipped"):
        return f"# Live poll skipped: {r['skipped']}\n"
    L = [f"# Live news poll cycle ({r['started'][:19]} UTC, $0, keyword rules only)", "",
         f"Tickers asked: {r['tickers']} ({r['calls']} calls, recent news only). New headlines: {r['new_headlines']}. Errors: {r['n_errors']} {r['errors']}.",
         f"Time: fetch {r['fetch_ms']} ms, classify {r['classify_ms']} ms, linked-name dose {r['link_ms']} ms ({r['linked_dose_rows']} rows), timeline refresh {r['timeline_ms']} ms; whole cycle {r['total_ms']} ms.", ""]
    n = r["new"]
    if len(n):
        cols = ["ticker", "time", "received_at", "age_minutes", "tier", "types", "stamp", "dose", "headline"]
        show = n.sort_values("time", ascending=False).head(n_show)[cols].copy()
        show["headline"] = show["headline"].str.slice(0, 80)
        L += ["## Newest classified headlines", "```", show.to_string(index=False), "```", ""]
        L += ["## Stamps", str(n["stamp"].value_counts().to_dict()), "", "## Tiers", str(n["tier"].value_counts().to_dict())]
    else:
        L += ["No new headlines this cycle."]
    if len(r["linked"]):
        L += ["", "## Linked-name dose (pillar spill, this cycle)", "```", r["linked"].sort_values("prop_dose", key=abs, ascending=False).head(n_show).to_string(index=False), "```"]
    return "\n".join(L) + "\n"
