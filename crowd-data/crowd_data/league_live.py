"""Live news intake (emci 2026-12-14): several free pipes feed ONE classifier, one store and one dose per story. Pipes: Finnhub company-news poll (recent only), Alpaca/Benzinga news
WebSocket (needs emci's free Alpaca keys), SEC EDGAR submissions poll (paper tier). Keyword rules only, no LLM, $0. Dial `league.anchor.live.enabled` (default off). Paper only."""
from __future__ import annotations

import json
import os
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


def focus(ticker: str, headline: str, al: dict | None, word_tickers: set | None = None) -> str:
    """Roundup headlines like "Micron upgraded, Instacart downgraded": keep only the clause that names this company, so one company's sign is not mixed with another's."""
    import re
    if al is None or not re.search(r"upgrad|downgrad|\bbeats?\b|\bmisses?\b", headline.lower()) or not re.search(r",| as | while | but ", headline):
        return headline
    parts = re.split(r",| as | while | but ", headline)
    mine = [p for p in parts if relevance(ticker, p, al, word_tickers)]
    return " ".join(mine) if 0 < len(mine) < len(parts) else headline


def classify(ticker: str, headline: str, source: str, url: str, ts: pd.Timestamp, cfg: dict, TR: dict, rules: dict, sessions: pd.DatetimeIndex | None = None,
             types_override: dict | None = None, tier_override: str | None = None, aliases: dict | None = None) -> dict:
    A = cfg["league"]["anchor"]
    tier, why = (tier_override, "filed paper (SEC EDGAR)") if tier_override else TI.tier_of(headline, source, url, TR)
    w = TI.knob_weight(tier, cfg) if A["tiers"].get("apply") else 1.0
    wt = set(A["live"].get("word_tickers", []))
    if types_override is not None:
        types = dict(types_override)
    elif LT.is_list(headline):
        types = {}
    else:
        types = {k: int(rules[k][0]) for k in LT.tag_headline(focus(ticker, headline, aliases, wt), rules)}
    types = LT.cap_types(types, cfg)                                     # one dose per headline: no double count
    st = stamp(types)
    if st == "untagged" and LT.info_kind(headline, LT.info_rules(cfg)):        # dial live.info_types: material, unsigned: tagged `info`, never dosed
        st = "info"
    sign = 1 if st == "good" else (-1 if st == "bad" else 0)
    dose = round(sign * float(A["news_tag_dose"]) * w, 4)
    day0 = LT.effective_day(ts, sessions, cfg) if sessions is not None and len(sessions) else None
    if day0 is None:                                                       # news newer than the stored price bars: land it by the calendar
        day0 = LT.calendar_day(ts, cfg)
    relevant = relevance(ticker, headline, aliases, set(cfg["league"]["anchor"]["live"].get("word_tickers", [])))
    if not relevant:                                                       # the story is about another company: no dose, shown as off-topic
        st, sign, dose = "off_topic", 0, 0.0
    return {"tier": tier, "tier_why": why, "trust": w, "types": ",".join(types), "stamp": st, "timing": LT.timing_of(ts, cfg), "day0": None if day0 is None else str(pd.Timestamp(day0).date()),
            "sign": sign, "dose": dose, "binary": st == "wait", "relevant": relevant, "flag_only": bool(st in ("good", "bad") and w == 0)}


def aliases(root: Path, cfg: dict) -> dict | None:
    """ticker -> name phrases that must appear (as whole words) in a headline for it to be about that company (dial `live.relevance`). From the SEC universe audit names plus `live.aliases`.
    A one- or two-letter first word (ON Semiconductor, AI...) is never used alone: such names need an explicit alias."""
    S = settings(cfg)
    if not S.get("relevance"):
        return None
    import re
    out: dict = {}
    ap = root / cfg["driver_lab"]["universe"]["audit_report"]
    drop = {"inc", "corp", "corporation", "holdings", "holding", "ltd", "co", "company", "plc", "class", "the", "group", "technologies", "technology", "international", "limited", "ag", "nv", "sa", "adr"}
    if ap.exists():
        for t, v in json.loads(ap.read_text()).get("tickers", {}).items():
            w = [x for x in re.findall(r"[a-z0-9]+", str(v.get("name") or "").lower()) if x not in drop]
            if w and len(w[0]) >= int(S["alias_min_chars"]):
                out[t] = {w[0]}
            elif len(w) >= 2 and len(w[0]) >= 2 and len(w[1]) >= int(S["alias_min_chars"]):
                out[t] = {f"{w[0]} {w[1]}"}                                # a short first word (GE Vernova) is used with the second word
    for t, extra in (S.get("aliases") or {}).items():
        out.setdefault(t, set()).update(x.lower() for x in extra)
    return out


def relevance(ticker: str, headline: str, al: dict | None, word_tickers: set | None = None) -> bool:
    """The headline names the company (any alias, whole words) or its ticker. A ticker that is also an English word (ON, NOW, NET, APP...) counts only as (T), $T or EXCHANGE:T.
    A ticker with no alias known counts only when its symbol is written in capitals (an unknown company name must not let every headline through)."""
    if al is None:
        return True
    if ticker not in al:
        import re as _re
        return bool(_re.search(rf"\b{_re.escape(ticker)}\b", str(headline)))
    import re
    h = str(headline)
    if ticker in (word_tickers or set()):
        if re.search(rf"\(\s*{re.escape(ticker)}\s*\)|\${re.escape(ticker)}\b|\b(NYSE|NASDAQ|Nasdaq):\s*{re.escape(ticker)}\b", h):
            return True
    elif re.search(rf"\b{re.escape(ticker)}\b", h):                      # the symbol written in capitals (case-sensitive)
        return True
    low = h.lower()
    return any(re.search(rf"\b{re.escape(a)}\b", low) for a in al[ticker])


def in_hours(now: pd.Timestamp, cfg: dict) -> bool:
    et = now.tz_convert(cfg["league"]["anchor"]["market_tz"])
    a, b = settings(cfg)["hours_et"]
    return et.weekday() < 5 and a <= et.strftime("%H:%M") <= b


def _read(p: Path) -> pd.DataFrame:
    return pd.read_parquet(p) if p.exists() else pd.DataFrame()


def _out(root: Path, cfg: dict) -> Path:
    o = root / settings(cfg)["out_dir"]
    o.mkdir(parents=True, exist_ok=True)
    return o


def health_update(root: Path, cfg: dict, pipe: str, ok: bool, new: int, now: pd.Timestamp, error: str = "") -> None:
    p = _out(root, cfg) / "pipe_health.json"
    h = json.loads(p.read_text()) if p.exists() else {}
    e = h.setdefault(pipe, {})
    if ok:
        e["last_ok"] = str(now)
        e["last_error"] = None
        if new:
            e["last_new"] = str(now)
    else:
        e["last_error"] = f"{now}: {error}"[:300]
    p.write_text(json.dumps(h, indent=1))


def health(root: Path, cfg: dict, now: pd.Timestamp | None = None) -> dict:
    """Per pipe: ok / STALE (no successful check inside stale_minutes during market hours) / never. A stale pipe is flagged; the others keep running."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    S = settings(cfg)
    p = root / S["out_dir"] / "pipe_health.json"
    h = json.loads(p.read_text()) if p.exists() else {}
    out = {}
    for pipe in S["pipes"]:
        e = h.get(pipe)
        if not e or not e.get("last_ok"):
            out[pipe] = {"status": "never run" if not e else "never succeeded", "last_error": (e or {}).get("last_error")}
            continue
        age = (now - pd.Timestamp(e["last_ok"])).total_seconds() / 60
        out[pipe] = {"status": "ok" if age <= float(S["stale_minutes"]) or not in_hours(now, cfg) else "STALE", "last_ok_minutes_ago": round(age, 1), "last_new": e.get("last_new"), "last_error": e.get("last_error")}
    lock = _out(root, cfg) / "alpaca_stream.lock"
    if "alpaca" in out and lock.exists():                      # a quiet stream (no article for our names) is not a dead one: show when ANY message last arrived
        try:
            b = json.loads(lock.read_text())
            out["alpaca"]["stream"] = {"state": b.get("state"), "connects": b.get("connects"), "messages": b.get("messages"), "last_message_any_ticker": b.get("last_message_any_ticker") or None, "heartbeat": b.get("beat")}
        except ValueError:
            pass
    return out


def same_story(a_head: str, b_head: str, n_chars: int, jaccard: float) -> bool:
    if TI._norm(a_head, n_chars) == TI._norm(b_head, n_chars):
        return True
    ta, tb = TI._tokens(a_head), TI._tokens(b_head)
    return len(ta) >= 3 and len(tb) >= 3 and len(ta & tb) / len(ta | tb) >= jaccard


def ingest(root: Path, cfg: dict, rows: list[dict], pipe: str, now: pd.Timestamp) -> pd.DataFrame:
    """rows: ticker, time (UTC Timestamp), headline, source, url [, types_override, tier_override]. Cross-pipe dedup: same ticker + same story inside the last `dedup_hours` is ONE story;
    the first arrival is classified and dosed, later copies only add their pipe to `also_seen_by`. Returns the NEW classified rows."""
    S = settings(cfg)
    out = _out(root, cfg)
    cp = out / "classified.parquet"
    old = _read(cp)
    n_chars = int(cfg["league"]["anchor"]["tiers"]["dedup"]["key_chars"])
    jac = float(S["dedup_jaccard"])
    horizon = now - pd.Timedelta(hours=float(S["dedup_hours"]))
    recent = old[pd.to_datetime(old["time"], utc=True) >= horizon] if len(old) else old
    seen = list(recent[["ticker", "headline", "url"]].itertuples(index=False)) if len(recent) else []
    TR, rules = TI.compile_rules(cfg), LT.compile_rules(cfg)
    al = aliases(root, cfg)
    cache: dict = {}
    fresh, also = [], {}
    for r in rows:
        t = r["ticker"]
        dup = next((s for s in seen if s.ticker == t and (s.url == r.get("url") or same_story(s.headline, r["headline"], n_chars, jac))), None)
        if dup is not None:
            also.setdefault((t, dup.url), set()).add(pipe)
            continue
        if t not in cache:
            b = LA._bars(root, t)
            cache[t] = None if b is None else b.index
        c = classify(t, r["headline"], r["source"], r.get("url", ""), r["time"], cfg, TR, rules, cache[t], r.get("types_override"), r.get("tier_override"), al if not r.get("tier_override") else None)
        fresh.append({"ticker": t, "time": r["time"], "headline": r["headline"], "source": r["source"], "url": r.get("url", ""), "pipe": pipe, **c, "also_seen_by": "", "received_at": now,
                      "classified_at": pd.Timestamp.now(tz="UTC"), "age_minutes": round((now - r["time"]).total_seconds() / 60, 1)})
        seen.append(type("S", (), {"ticker": t, "headline": r["headline"], "url": r.get("url", "")})())
    new = pd.DataFrame(fresh)
    if len(new) or also:
        base = old if len(old) else pd.DataFrame(columns=new.columns)
        if also and len(base):
            for (t, u), pipes in also.items():
                m = (base["ticker"] == t) & (base["url"] == u)
                if m.any():
                    base.loc[m, "also_seen_by"] = base.loc[m, "also_seen_by"].apply(lambda x: ",".join(sorted(set(filter(None, str(x).split(","))) | pipes)))
        (pd.concat([base, new], ignore_index=True) if len(new) else base).drop_duplicates(subset=["ticker", "url"]).to_parquet(cp, index=False)
    return new


def link(root: Path, cfg: dict, cls: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Dose the pillar-linked names from the saved pillar weights (league/pillar_weights.parquet from `--task prop`)."""
    A = cfg["league"]["anchor"]
    wp = root / cfg["league"]["out_dir"] / "pillar_weights.parquet"
    if not len(cls) or not wp.exists():
        return pd.DataFrame()
    from . import league_prop as LP
    wts = pd.read_parquet(wp)
    a = cls[cls["ticker"].isin(set(wts["pillar"].unique())) & cls["day0"].notna() & ((cls["sign"] != 0) | cls["binary"])]
    if a.empty:
        return pd.DataFrame()
    an = pd.DataFrame({"ticker": a["ticker"], "day0": pd.to_datetime(a["day0"]), "sign": a["sign"].astype(float), "dose": a["dose"].abs().where(~a["binary"], float(A["news_tag_dose"]) * a["trust"])})
    linked = LP.propagate(an, wts, {t: None for t in set(wts["name"])})
    if len(linked):
        linked = linked.assign(received_at=now)
        out = _out(root, cfg)
        pd.concat([_read(out / "linked_dose.parquet"), linked], ignore_index=True).to_parquet(out / "linked_dose.parquet", index=False)
    return linked


def refresh_timeline(root: Path, cfg: dict) -> int:
    from . import league_morning as LM
    t0 = time.perf_counter()
    LM.cli(root, cfg)
    return round((time.perf_counter() - t0) * 1000)


def _finish(root, cfg, now, pipe, new, t_all, extra, update_timeline, errors):
    S = settings(cfg)
    link_t0 = time.perf_counter()
    linked = link(root, cfg, new, now) if len(new) else pd.DataFrame()
    link_ms = round((time.perf_counter() - link_t0) * 1000)
    do_tl = S.get("timeline_update", True) if update_timeline is None else update_timeline
    stamped = len(new) and bool(new["stamp"].isin(["good", "bad", "mixed", "wait"]).any())      # a cycle of only untagged headlines changes nothing on the timeline
    tl_ms = refresh_timeline(root, cfg) if (do_tl and stamped) else None
    row = {"pipe": pipe, "started": str(now), "finished": str(pd.Timestamp.now(tz="UTC")), "new_headlines": len(new), "linked_dose_rows": int(len(linked)), "errors": errors[:10], "n_errors": len(errors),
           "link_ms": link_ms, "timeline_ms": tl_ms, "total_ms": round((time.perf_counter() - t_all) * 1000), **extra}
    with open(_out(root, cfg) / "poll_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return {**row, "new": new, "linked": linked}


def _gate(root: Path, cfg: dict, now: pd.Timestamp, force: bool, name: str):
    S = settings(cfg)
    if not S.get("enabled"):
        return {"skipped": "league.anchor.live.enabled is off (dial)"}, None
    if not force and not in_hours(now, cfg):
        return {"skipped": "outside market hours (ET)"}, None
    lock = _out(root, cfg) / f"{name}.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime < float(S["lock_minutes"]) * 60:
        return {"skipped": f"another {name} run is still going (lock file)"}, None
    lock.write_text(str(now))
    return None, lock


def pick_tickers(root: Path, cfg: dict, everyone: list[str]) -> list[str]:
    """Every cycle: the priority names (named pillars + names with a manual event) so the names that matter are never more than one cycle old; plus the next `rest_per_cycle` of the rest in rotation,
    so the whole list is covered every few cycles inside the free rate limit. rest_per_cycle 0 = everyone every cycle."""
    S, A = settings(cfg), cfg["league"]["anchor"]
    n = int(S["rest_per_cycle"])
    if n <= 0:
        return everyone
    pri = {t for t in A["pillars"]["named"]} | {t for m in (A["timeline"].get("manual_events") or []) for t in m["tickers"]} | {m["ticker"] for m in (A["pillars"].get("manual_anchors") or [])}
    pri = [t for t in everyone if t in pri]
    rest = [t for t in everyone if t not in pri]
    sp = _out(root, cfg) / "rotation.json"
    pos = int(json.loads(sp.read_text()).get("pos", 0)) if sp.exists() else 0
    take = [rest[(pos + i) % len(rest)] for i in range(min(n, len(rest)))] if rest else []
    sp.write_text(json.dumps({"pos": (pos + n) % max(1, len(rest))}))
    return pri + take


def poll(root: Path, cfg: dict, get, limiter, now: pd.Timestamp | None = None, tickers: list[str] | None = None, force: bool = False, update_timeline: bool | None = None) -> dict:
    """Pipe 1: Finnhub company-news, recent days only (from the newest stored date), then the shared intake."""
    A, S = cfg["league"]["anchor"], settings(cfg)
    now = pd.Timestamp.now(tz="UTC") if now is None else (now if now.tzinfo else now.tz_localize("UTC"))
    skip, lock = _gate(root, cfg, now, force, "poll")
    if skip:
        return skip
    t_all = time.perf_counter()
    try:
        nd = root / "store" / "talk" / "finnhub_news"
        names = tickers or pick_tickers(root, cfg, sorted(p.stem for p in nd.glob("*.parquet")))
        today = pd.Timestamp(now.tz_convert(A["market_tz"]).date())
        rows, errors, calls = [], [], 0
        t0 = time.perf_counter()
        for t in names:
            p = nd / f"{t}.parquet"
            old = _read(p)
            last = pd.to_datetime(old["time"], utc=True).max() if len(old) else None
            start = pd.Timestamp(last.tz_convert(A["market_tz"]).date()) if last is not None else today - pd.Timedelta(days=int(S["backfill_days"]))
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
                pd.concat([old, pd.DataFrame(fresh)], ignore_index=True).drop_duplicates(subset=["url"]).sort_values("time").to_parquet(p, index=False)
                rows.extend(fresh)
        fetch_ms = round((time.perf_counter() - t0) * 1000)
        ok = len(errors) < max(1, len(names) // 2)
        health_update(root, cfg, "finnhub", ok, len(rows), now, "; ".join(errors[:3]))
        t1 = time.perf_counter()
        new = ingest(root, cfg, rows, "finnhub", now)
        return _finish(root, cfg, now, "finnhub", new, t_all, {"tickers": len(names), "calls": calls, "fetch_ms": fetch_ms, "classify_ms": round((time.perf_counter() - t1) * 1000)}, update_timeline, errors)
    finally:
        lock.unlink(missing_ok=True)


def sec_rows(subs: dict, ticker: str, cik: int, cfg: dict, since: pd.Timestamp, seen: set) -> list[dict]:
    """New filings from one data.sec.gov submissions document -> intake rows (paper tier 1; 8-K item codes -> types; sign from the item map, unknown = binary WAIT)."""
    S = settings(cfg)
    rec = (subs.get("filings") or {}).get("recent") or {}
    out = []
    items_map = S["sec_item_types"]
    for i, acc in enumerate(rec.get("accessionNumber", [])):
        form = rec["form"][i]
        if form not in S["sec_forms"] or acc in seen:
            continue
        ts = pd.Timestamp(rec["acceptanceDateTime"][i])
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        if ts < since:
            continue
        items = [x for x in str(rec.get("items", [""] * (i + 1))[i] or "").split(",") if x]
        types = {}
        for it in items:
            if it in items_map:
                types[items_map[it]["type"]] = int(items_map[it]["sign"])
        doc = rec.get("primaryDocument", [""] * (i + 1))[i]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
        out.append({"ticker": ticker, "time": ts, "headline": f"{ticker} filed {form}" + (f" (items {','.join(items)})" if items else ""), "source": "SEC EDGAR", "url": url,
                    "types_override": types if types else ({f"sec_{form.lower().replace('-', '').replace(' ', '')}": 0}), "tier_override": "1", "acc": acc})
    return out


def sec_poll(root: Path, cfg: dict, get_json, ciks: dict, now: pd.Timestamp | None = None, force: bool = False, update_timeline: bool | None = None) -> dict:
    """Pipe 3: SEC submissions JSON for each ticker's CIK (official data.sec.gov API; the rate stays under the SEC's 10 requests a second via `get_json`'s own limiter)."""
    now = pd.Timestamp.now(tz="UTC") if now is None else (now if now.tzinfo else now.tz_localize("UTC"))
    skip, lock = _gate(root, cfg, now, force, "sec")
    if skip:
        return skip
    S = settings(cfg)
    t_all = time.perf_counter()
    try:
        out = _out(root, cfg)
        sp = out / "sec_seen.json"
        seen = set(json.loads(sp.read_text())) if sp.exists() else set()
        since = now - pd.Timedelta(days=int(S["backfill_days"])) if not seen else now - pd.Timedelta(days=int(S["backfill_days"]))
        rows, errors, calls = [], [], 0
        for t, cik in sorted(ciks.items()):
            calls += 1
            try:
                subs = get_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
            except Exception as e:                                   # one company failing never stops the rest
                errors.append(f"{t}: {e}")
                continue
            if subs:
                rows.extend(sec_rows(subs, t, cik, cfg, since, seen))
        health_update(root, cfg, "sec", len(errors) < max(1, len(ciks) // 2), len(rows), now, "; ".join(errors[:3]))
        new = ingest(root, cfg, rows, "sec", now)
        sp.write_text(json.dumps(sorted(seen | {r["acc"] for r in rows})))
        return _finish(root, cfg, now, "sec", new, t_all, {"tickers": len(ciks), "calls": calls}, update_timeline, errors)
    finally:
        lock.unlink(missing_ok=True)


def alpaca_rows(msg: dict, tickers: set) -> list[dict]:
    """One Alpaca/Benzinga news message (T == 'n') -> intake rows, one per symbol we follow."""
    if msg.get("T") != "n":
        return []
    ts = pd.Timestamp(msg.get("created_at"))
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return [{"ticker": s, "time": ts, "headline": msg.get("headline", ""), "source": "Benzinga (Alpaca)", "url": msg.get("url") or f"alpaca:{msg.get('id')}"} for s in msg.get("symbols", []) if s in tickers]


def alpaca_poll(root: Path, cfg: dict, get_json, now: pd.Timestamp | None = None, force: bool = False, update_timeline: bool | None = None) -> dict:
    """Pipe 2 for the scheduled cycle: Alpaca/Benzinga news over REST, incremental from the newest article seen (no long-lived connection, so it never collides with a stream; 200 calls a minute allowed, a cycle uses a few).
    `get_json(url)` returns the parsed JSON (keys never leave the callable)."""
    now = pd.Timestamp.now(tz="UTC") if now is None else (now if now.tzinfo else now.tz_localize("UTC"))
    skip, lock = _gate(root, cfg, now, force, "alpaca")
    if skip:
        return skip
    S = settings(cfg)
    t_all = time.perf_counter()
    errors, rows, pages = [], [], 0
    try:
        out = _out(root, cfg)
        sp = out / "alpaca_since.json"
        since = pd.Timestamp(json.loads(sp.read_text())["since"]) if sp.exists() else now - pd.Timedelta(days=int(S["backfill_days"]))
        tickers = {p.stem for p in (root / "store" / "talk" / "finnhub_news").glob("*.parquet")}
        newest, token = since, None
        for _ in range(int(S["alpaca_max_pages"])):                       # newest first: the latest articles are never the ones left behind by the page cap
            url = f"{S['alpaca_rest']}?start={since.strftime('%Y-%m-%dT%H:%M:%SZ')}&limit=50&sort=desc" + (f"&page_token={token}" if token else "")
            js = get_json(url) or {}
            pages += 1
            for art in js.get("news", []):
                rows.extend(alpaca_rows({"T": "n", **art}, tickers))
                ts = pd.Timestamp(art.get("created_at"))
                newest = max(newest, ts if ts.tzinfo else ts.tz_localize("UTC"))
            token = js.get("next_page_token")
            if not token:
                break
        health_update(root, cfg, "alpaca", True, len(rows), now)
        if newest > since:
            sp.write_text(json.dumps({"since": str(newest + pd.Timedelta(seconds=1))}))
    except Exception as e:
        errors.append(str(e))
        health_update(root, cfg, "alpaca", False, 0, now, str(e))
    finally:
        lock.unlink(missing_ok=True)
    new = ingest(root, cfg, rows, "alpaca", now)
    return _finish(root, cfg, now, "alpaca", new, t_all, {"pages": pages, "rows_for_our_tickers": len(rows)}, update_timeline, errors)


def live_cycle(root: Path, cfg: dict, pipes: dict, now: pd.Timestamp | None = None, force: bool = False) -> dict:
    """One scheduled cycle: every pipe in turn (Finnhub, SEC, Alpaca REST), cross-pipe dedup in the shared intake, ONE timeline refresh at the end if any pipe brought a stamped headline.
    `pipes` maps name -> callable(update_timeline=False) returning that pipe's result dict. A pipe that raises or is skipped never stops the others."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    res, stamped = {}, False
    for name, fn in pipes.items():
        try:
            r = fn()
        except Exception as e:
            r = {"error": f"{type(e).__name__}: {e}"}
            health_update(root, cfg, name, False, 0, now, r["error"])
        res[name] = r
        n = r.get("new")
        if n is not None and len(n) and n["stamp"].isin(["good", "bad", "mixed", "wait"]).any():
            stamped = True
    res["timeline_ms"] = refresh_timeline(root, cfg) if (stamped and settings(cfg).get("timeline_update", True)) else None
    return res


def alpaca_listen(root: Path, cfg: dict, connect, key: str, secret: str, seconds: float, now: pd.Timestamp | None = None, update_timeline: bool | None = None, force: bool = False) -> dict:
    """Pipe 2: Alpaca news WebSocket for `seconds` (one connection; a second one is refused by Alpaca). `connect(url)` returns an object with send(str), recv(timeout) -> str, close()."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    skip, lock = _gate(root, cfg, now, force, "alpaca")
    if skip:
        return skip
    S = settings(cfg)
    t_all = time.perf_counter()
    errors, rows, got = [], [], 0
    try:
        tickers = {p.stem for p in (root / "store" / "talk" / "finnhub_news").glob("*.parquet")}
        ws = connect(S["alpaca_url"])
        try:
            ws.send(json.dumps({"action": "auth", "key": key, "secret": secret}))
            ok = False                                            # Alpaca first sends "connected" (not a login); only msg "authenticated" proves the key worked
            for _ in range(3):
                first = ws.recv(10)
                msgs = json.loads(first) if first else []
                if any(m.get("T") == "error" for m in msgs):
                    raise RuntimeError(f"auth refused: {str(first)[:200]}")
                if any(m.get("msg") == "authenticated" for m in msgs):
                    ok = True
                    break
            if not ok:
                raise RuntimeError("auth not confirmed: no 'authenticated' message")
            ws.send(json.dumps({"action": "subscribe", "news": ["*"]}))
            end = time.monotonic() + float(seconds)
            while time.monotonic() < end:
                try:
                    raw = ws.recv(max(0.5, min(5.0, end - time.monotonic())))
                except TimeoutError:
                    continue
                for m in json.loads(raw) if raw else []:
                    if m.get("T") == "error":
                        raise RuntimeError(f"stream error: {m}")
                    got += 1
                    rows.extend(alpaca_rows(m, tickers))
        finally:
            ws.close()
        health_update(root, cfg, "alpaca", True, len(rows), now)
    except Exception as e:
        errors.append(str(e))
        health_update(root, cfg, "alpaca", False, 0, now, str(e))
    finally:
        lock.unlink(missing_ok=True)
    new = ingest(root, cfg, rows, "alpaca", now)
    return _finish(root, cfg, now, "alpaca", new, t_all, {"messages_seen": got, "rows_for_our_tickers": len(rows)}, update_timeline, errors)


def _beat(lock: Path, now: pd.Timestamp, extra: dict | None = None) -> None:
    lock.write_text(json.dumps({"beat": str(now), "pid": os.getpid(), **(extra or {})}))


def stream_alive(root: Path, cfg: dict, now: pd.Timestamp | None = None) -> bool:
    """True when a stream process has written its heartbeat recently (the keep-alive task uses this to decide whether to start one)."""
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    lock = _out(root, cfg) / "alpaca_stream.lock"
    if not lock.exists():
        return False
    try:
        beat = pd.Timestamp(json.loads(lock.read_text())["beat"])
    except Exception:
        return False
    return (now - beat).total_seconds() < float(settings(cfg)["stream_dead_seconds"])


def alpaca_stream(root: Path, cfg: dict, connect, key: str, secret: str, now_fn=None, sleep=time.sleep, max_seconds: float | None = None, stop=None, catchup=None) -> dict:
    """Pipe 2, push: ONE long-lived Alpaca news WebSocket (Alpaca allows one connection per key). Each pushed article is classified, dosed, linked to follower names and, when stamped,
    the timeline is refreshed (at most once per `stream_timeline_min_seconds`; a stamped headline that arrives inside the gap is picked up at the next quiet moment).
    Drops reconnect with backoff; a refused extra connection (406 / connection limit) waits longer. A heartbeat file lets the keep-alive task see the stream is up and never start a second one.
    `connect(url)` returns an object with send(str), recv(timeout) -> str, close()."""
    S = settings(cfg)
    now_fn = now_fn or (lambda: pd.Timestamp.now(tz="UTC"))
    started = now_fn()
    out = _out(root, cfg)
    lock = out / "alpaca_stream.lock"
    if stream_alive(root, cfg, started):
        return {"skipped": "another stream is already running (heartbeat is fresh)"}
    tickers = {p.stem for p in (root / "store" / "talk" / "finnhub_news").glob("*.parquet")}
    stats = {"connects": 0, "messages": 0, "articles_for_us": 0, "new_headlines": 0, "stamped": 0, "timeline_refreshes": 0, "errors": [], "started": str(started)}
    backoff = float(S["stream_backoff_start"])
    last_tl, pending_tl, last_msg = None, False, ""
    mono0 = time.monotonic()

    def done() -> bool:
        if stop is not None and stop():
            return True
        if max_seconds is not None and time.monotonic() - mono0 >= max_seconds:
            return True
        return not stream_hours(now_fn(), cfg)

    def maybe_timeline(force: bool = False) -> None:
        nonlocal last_tl, pending_tl
        if not pending_tl:
            return
        t = time.monotonic()
        if force or last_tl is None or t - last_tl >= float(S["stream_timeline_min_seconds"]):
            refresh_timeline(root, cfg)
            last_tl, pending_tl = time.monotonic(), False
            stats["timeline_refreshes"] += 1

    try:
        while not done():
            ws = None
            try:
                _beat(lock, now_fn(), {"state": "connecting"})
                ws = connect(S["alpaca_url"])
                ws.send(json.dumps({"action": "auth", "key": key, "secret": secret}))
                ok = False
                for _ in range(3):
                    first = ws.recv(10)
                    msgs = json.loads(first) if first else []
                    if any(m.get("T") == "error" for m in msgs):
                        raise RuntimeError(f"auth refused: {str(first)[:200]}")
                    if any(m.get("msg") == "authenticated" for m in msgs):
                        ok = True
                        break
                if not ok:
                    raise RuntimeError("auth not confirmed: no 'authenticated' message")
                ws.send(json.dumps({"action": "subscribe", "news": ["*"]}))
                stats["connects"] += 1
                backoff = float(S["stream_backoff_start"])
                if catchup is not None:                                    # whatever was published while no stream was up (start of day, a drop, a restart) is fetched once, newest first
                    try:
                        c = catchup()
                        stats["catchup_new"] = stats.get("catchup_new", 0) + int(c.get("new_headlines", 0))
                        nn = c.get("new")
                        if nn is not None and len(nn) and nn["stamp"].isin(["good", "bad", "mixed", "wait"]).any():
                            pending_tl = True
                    except Exception as e:
                        stats["errors"].append(f"catchup {type(e).__name__}: {e}"[:200])
                health_update(root, cfg, "alpaca", True, 0, now_fn())
                while not done():
                    _beat(lock, now_fn(), {"state": "streaming", "connects": stats["connects"], "articles_for_us": stats["articles_for_us"], "messages": stats["messages"], "timeline_refreshes": stats["timeline_refreshes"], "last_message_any_ticker": last_msg})
                    try:
                        raw = ws.recv(float(S["stream_idle_seconds"]))
                        if raw:
                            last_msg = str(now_fn())
                    except TimeoutError:
                        maybe_timeline()
                        health_update(root, cfg, "alpaca", True, 0, now_fn())
                        continue
                    msgs = json.loads(raw) if raw else []
                    rows = []
                    for m in msgs:
                        if m.get("T") == "error":
                            raise RuntimeError(f"stream error: {m}")
                        stats["messages"] += 1
                        rows.extend(alpaca_rows(m, tickers))
                    if not rows:
                        maybe_timeline()
                        continue
                    stats["articles_for_us"] += len(rows)
                    now = now_fn()
                    t_all = time.perf_counter()
                    new = ingest(root, cfg, rows, "alpaca", now)
                    r = _finish(root, cfg, now, "alpaca", new, t_all, {"mode": "push", "rows_for_our_tickers": len(rows)}, False, [])
                    stats["new_headlines"] += int(r["new_headlines"])
                    if len(new) and new["stamp"].isin(["good", "bad", "mixed", "wait"]).any():
                        stats["stamped"] += int(new["stamp"].isin(["good", "bad", "mixed", "wait"]).sum())
                        pending_tl = True
                    health_update(root, cfg, "alpaca", True, len(rows), now)
                    maybe_timeline()
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"
                stats["errors"].append(msg[:200])
                health_update(root, cfg, "alpaca", False, 0, now_fn(), msg)
                wait = float(S["stream_limit_wait"]) if ("406" in msg or "limit" in msg.lower()) else backoff
                backoff = min(backoff * 2, float(S["stream_backoff_max"]))
                maybe_timeline(force=True)
                if not done():
                    sleep(wait)
            finally:
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass
        maybe_timeline(force=True)
    finally:
        lock.unlink(missing_ok=True)
    stats["finished"] = str(now_fn())
    stats["errors"] = stats["errors"][-10:]
    return stats


def stream_hours(now: pd.Timestamp, cfg: dict) -> bool:
    """The stream runs weekdays inside `stream_hours_et` (wider than the poll window: pre-market and after-hours news count for the morning read)."""
    et = now.tz_convert("America/New_York")
    if et.weekday() >= 5:
        return False
    a, b = settings(cfg)["stream_hours_et"]
    return a <= et.strftime("%H:%M") <= b


def load_news_all(root: Path, cfg: dict) -> pd.DataFrame:
    """Everything the morning read and the timeline may see: the stored Finnhub headlines PLUS the live pipes that Finnhub does not carry (Alpaca push, SEC). Before this the Alpaca
    headlines were dosed and stored but never reached the timeline. A live row that Finnhub also has (same ticker, same story inside `dedup_hours`) is dropped, so one story = one row."""
    base = LT.load_news(root)
    f = _out(root, cfg) / "classified.parquet"
    if not f.exists():
        return base
    live = pd.read_parquet(f)
    live = live[live["pipe"].isin([p for p in settings(cfg)["pipes"] if p != "finnhub"])] if "pipe" in live else live.iloc[0:0]
    if live.empty:
        return base
    S = settings(cfg)
    keep = []
    bt = pd.to_datetime(base["time"], utc=True) if len(base) else pd.Series([], dtype="datetime64[ns, UTC]")
    by = {t: g for t, g in base.assign(_t=bt).groupby("ticker")} if len(base) else {}
    for r in live.itertuples():
        g = by.get(r.ticker)
        dup = False
        if g is not None:
            t = pd.Timestamp(r.time)
            t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
            near = g[(g["_t"] - t).abs() <= pd.Timedelta(hours=float(S["dedup_hours"]))]
            dup = any(same_story(r.headline, h, int(cfg["league"]["anchor"]["tiers"]["dedup"]["key_chars"]), float(S["dedup_jaccard"])) for h in near["headline"])
        keep.append(not dup)
    live = live[keep]
    cols = [c for c in base.columns if c in live.columns] or ["ticker", "time", "headline"]
    return pd.concat([base, live[cols]], ignore_index=True)


def report_md(r: dict, n_show: int = 12) -> str:
    if r.get("skipped"):
        return f"# Live poll skipped: {r['skipped']}\n"
    L = [f"# Live news cycle, pipe {r.get('pipe')} ({r['started'][:19]} UTC, $0, keyword rules only)", "",
         f"New headlines: {r['new_headlines']}. Errors: {r['n_errors']} {r['errors']}.",
         "Time: " + ", ".join(f"{k} {r[k]} ms" for k in ("fetch_ms", "classify_ms", "link_ms", "timeline_ms", "total_ms") if r.get(k) is not None) + f". Linked-name dose rows: {r['linked_dose_rows']}.", ""]
    n = r["new"]
    if len(n):
        cols = ["ticker", "time", "received_at", "age_minutes", "pipe", "tier", "types", "stamp", "dose", "headline"]
        show = n.sort_values("time", ascending=False).head(n_show)[cols].copy()
        show["headline"] = show["headline"].str.slice(0, 80)
        L += ["## Newest classified headlines", "```", show.to_string(index=False), "```", "", "Stamps " + str(n["stamp"].value_counts().to_dict()), "Tiers " + str(n["tier"].value_counts().to_dict())]
    else:
        L += ["No new headlines this cycle."]
    if len(r["linked"]):
        L += ["", "## Linked-name dose (pillar spill, this cycle)", "```", r["linked"].sort_values("prop_dose", key=abs, ascending=False).head(n_show).to_string(index=False), "```"]
    return "\n".join(L) + "\n"
