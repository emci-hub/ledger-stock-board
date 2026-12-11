"""AI news reader (Part 7 step 1c, emci 2026-12-10 13:25Z). Descriptive, not a trial.

1) news-fetch: company headlines from Alpha Vantage NEWS_SENTIMENT (the site's key; budgeted; resumable) ->
   store/news/<TICKER>.parquet (time, title, summary, source, url, Alpha Vantage's own sentiment kept separate).
2) news-tag: ONE Claude model (driver_lab.news_ai.model) reads each headline + summary and returns event type,
   scope, direction, related tickers and a confidence (structured JSON). Tags are cached by url, so a headline is
   paid for once. The AI decides WHAT and WHICH WAY; it never sizes the impact.
3) Impact size is MEASURED: for each (type, direction), the median Day-0 |move vs SPY| in "x a normal day" units from
   past events. No cap: a type that moves stocks 12x shows 12x.
4) Hand check: a sample of tagged headlines is written for emci / Claude to label; agreement is computed. Below
   min_agreement the tags are not trusted (and a second model + judge is the next step, not before).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

NEWS_COLS = ["ticker", "published", "title", "summary", "source", "url", "av_sentiment", "av_relevance"]
TAG_COLS = ["url", "ticker", "published", "event_type", "scope", "direction", "related", "confidence", "reason",
            "model", "tagged_at"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("news_ai") or {}


# ---------------- 1) headlines ----------------
def _av_time(s: str) -> pd.Timestamp:
    return pd.to_datetime(s, format="%Y%m%dT%H%M%S", utc=True, errors="coerce")


def parse_feed(raw: dict, ticker: str) -> pd.DataFrame:
    rows = []
    for it in (raw or {}).get("feed") or []:
        mine = next((x for x in it.get("ticker_sentiment") or [] if str(x.get("ticker")).upper() == ticker), {})
        rows.append({"ticker": ticker, "published": _av_time(it.get("time_published", "")), "title": it.get("title"),
                     "summary": it.get("summary"), "source": it.get("source"), "url": it.get("url"),
                     "av_sentiment": pd.to_numeric(mine.get("ticker_sentiment_score"), errors="coerce"),
                     "av_relevance": pd.to_numeric(mine.get("relevance_score"), errors="coerce")})
    return pd.DataFrame(rows, columns=NEWS_COLS)


def windows(cfg: dict) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    S = settings(cfg)
    a, end = pd.Timestamp(S["start"]), pd.Timestamp(S["end"])
    out = []
    while a <= end:
        b = min(a + pd.Timedelta(days=S["window_days"] - 1), end)
        out.append((a, b))
        a = b + pd.Timedelta(days=1)
    return out


def read_news(root: Path, ticker: str) -> pd.DataFrame | None:
    p = root / "store" / "news" / f"{ticker}.parquet"
    return pd.read_parquet(p) if p.exists() else None


def fetch(cfg: dict, root: Path, get, tickers: list[str], log=print) -> dict:
    """get(params) -> Alpha Vantage JSON. Resumable: windows already fetched (state file) are skipped; stops at
    daily_budget calls. An Alpha Vantage 'Note'/'Information' (limit hit) stops the run without marking the window."""
    S = settings(cfg)
    d = root / "store" / "news"
    d.mkdir(parents=True, exist_ok=True)
    state_p = d / "_fetched.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    calls, added = 0, 0
    for t in tickers:
        done = set(state.get(t, []))
        for a, b in windows(cfg):
            key = f"{a.date()}_{b.date()}"
            if key in done:
                continue
            if calls >= S["daily_budget"]:
                log(f"budget of {S['daily_budget']} calls used; rerun tomorrow to continue")
                state_p.write_text(json.dumps(state))
                return {"calls": calls, "added": added, "finished": False}
            raw = get({"function": S["av_function"], "tickers": t, "limit": S["av_limit"], "sort": "EARLIEST",
                       "time_from": a.strftime("%Y%m%dT0000"), "time_to": b.strftime("%Y%m%dT2359")})
            calls += 1
            if not isinstance(raw, dict) or "feed" not in raw:
                msg = str((raw or {}).get("Note") or (raw or {}).get("Information") or raw)[:160]
                log(f"{t} {key}: no feed ({msg}); stopping")
                state_p.write_text(json.dumps(state))
                return {"calls": calls, "added": added, "finished": False}
            new = parse_feed(raw, t)
            old = read_news(root, t)
            allr = pd.concat([old, new], ignore_index=True) if old is not None and len(old) else new
            allr = allr.drop_duplicates("url").sort_values("published").reset_index(drop=True)
            allr.to_parquet(d / f"{t}.parquet", index=False)
            added += len(new)
            state.setdefault(t, []).append(key)
            log(f"{t} {key}: {len(new)} headlines")
    state_p.write_text(json.dumps(state))
    return {"calls": calls, "added": added, "finished": True}


# ---------------- 2) AI tags ----------------
def schema(cfg: dict, universe: list[str]) -> dict:
    types = list(settings(cfg)["event_types"])
    return {"type": "object", "additionalProperties": False,
            "required": ["event_type", "scope", "direction", "related", "confidence", "reason"],
            "properties": {
                "event_type": {"type": "string", "enum": types},
                "scope": {"type": "string", "enum": ["WORLD", "SECTOR", "COMPANY"]},
                "direction": {"type": "string", "enum": ["up", "down", "unclear"]},
                "related": {"type": "array", "items": {"type": "string", "enum": universe}},
                "confidence": {"type": "number"},
                "reason": {"type": "string"}}}


def system_prompt(cfg: dict) -> str:
    types = ", ".join(settings(cfg)["event_types"])
    return (
        "You label financial news headlines for a research database. For the headline and summary given, say what "
        "kind of event it reports for the named company, using only what the text says.\n"
        f"event_type: one of {types}. NOT_NEWS = market recaps, lists, opinion pieces with no new event. MACRO = "
        "economy-wide data or central bank news. POLICY = a government action (export rules, tariffs, executive "
        "orders, subsidies). Prefer the most specific type.\n"
        "scope: WORLD (moves the whole market), SECTOR (an industry), COMPANY (this company's own news).\n"
        "direction: up or down = the likely direction for the named company's stock as the text frames it; "
        "unclear when the text does not say or is mixed. Do not guess.\n"
        "related: other tickers from the allowed list that the text says are directly affected (customers, "
        "suppliers, competitors named in it). Empty if none.\n"
        "confidence: 0 to 1, how sure you are of event_type and direction.\n"
        "reason: one short sentence.\n"
        "Do not estimate how big the move will be.")


def make_call(cfg: dict, universe: list[str]):
    """Real Claude call (needs the anthropic package and a key / `ant auth login`). Returns call(title, summary,
    ticker) -> dict or None (refusal / bad output)."""
    import anthropic
    S = settings(cfg)
    client = anthropic.Anthropic()
    sysp, sch = system_prompt(cfg), schema(cfg, universe)
    gap = 1.0 / max(1, S["max_per_second"])

    def call(title: str, summary: str, ticker: str) -> dict | None:
        time.sleep(gap)
        r = client.messages.create(
            model=S["model"], max_tokens=S["max_tokens"],
            system=[{"type": "text", "text": sysp, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": S["effort"], "format": {"type": "json_schema", "schema": sch}},
            messages=[{"role": "user", "content": f"Company: {ticker}\nHeadline: {title}\nSummary: {summary or ''}"}])
        if r.stop_reason != "end_turn":
            return None
        text = next((b.text for b in r.content if b.type == "text"), None)
        return json.loads(text) if text else None

    return call


def read_tags(root: Path, ticker: str) -> pd.DataFrame | None:
    p = root / "store" / "news" / f"{ticker}_tags.parquet"
    return pd.read_parquet(p) if p.exists() else None


def tag(cfg: dict, root: Path, call, tickers: list[str], limit: int | None = None, log=print) -> dict:
    """Tags untagged headlines (cache by url). call(title, summary, ticker) -> dict or None."""
    S = settings(cfg)
    out = {}
    for t in tickers:
        news = read_news(root, t)
        if news is None or news.empty:
            out[t] = {"tagged": 0, "note": "no headlines (run news-fetch)"}
            continue
        old = read_tags(root, t)
        seen = set(old["url"]) if old is not None and len(old) else set()
        todo = news[~news["url"].isin(seen)]
        if limit is not None:
            todo = todo.head(limit)
        rows, failed = [], 0
        for r in todo.itertuples(index=False):
            try:
                res = call(r.title, r.summary, t)
            except Exception as e:  # noqa: BLE001 - one headline failing never stops the rest
                failed += 1
                log(f"{t}: FAILED {str(e)[:120]}")
                continue
            if not res:
                failed += 1
                continue
            rows.append({"url": r.url, "ticker": t, "published": r.published, "event_type": res["event_type"],
                         "scope": res["scope"], "direction": res["direction"], "related": ",".join(res["related"]),
                         "confidence": float(res["confidence"]), "reason": res["reason"], "model": S["model"],
                         "tagged_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")})
        new = pd.DataFrame(rows, columns=TAG_COLS)
        allr = pd.concat([old, new], ignore_index=True) if old is not None and len(old) and len(new) else (
            new if old is None or not len(old) else old)
        allr.to_parquet(root / "store" / "news" / f"{t}_tags.parquet", index=False)
        out[t] = {"tagged": len(new), "failed": failed, "total": len(allr)}
        log(f"{t}: {len(new)} tagged ({failed} failed), {len(allr)} total")
    return out


# ---------------- 3) events + measured impact ----------------
def events(tags: pd.DataFrame | None, days, cfg: dict, open_hm=(9, 30)) -> pd.DataFrame:
    """AI tags -> events (first session that opens after publication; confident, real news only)."""
    cols = ["i", "type", "date", "detail", "severity", "hint", "evidence", "scope", "direction"]
    S = settings(cfg)
    if tags is None or tags.empty:
        return pd.DataFrame(columns=cols)
    from .event_decay import _known_at_open
    days = pd.DatetimeIndex(sorted(pd.to_datetime(pd.Series(days)).unique()))
    drv = S["event_types"]
    rows = []
    for r in tags.itertuples(index=False):
        if drv.get(r.event_type) is None or not r.confidence >= S["min_confidence"]:
            continue
        i = _known_at_open(days, r.published, pd.Timestamp(r.published).tz_convert(None).normalize(), open_hm)
        if i is None:
            continue
        sev = 1.0 if r.direction == "up" else -1.0 if r.direction == "down" else np.nan
        rows.append({"i": i, "type": f"AI_{r.event_type}", "date": days[i], "detail": str(r.reason)[:120],
                     "severity": sev, "hint": drv[r.event_type], "evidence": r.url, "scope": r.scope,
                     "direction": r.direction})
    df = pd.DataFrame(rows, columns=cols)
    return df.drop_duplicates(["i", "type", "direction"]).sort_values("i").reset_index(drop=True)


def impact_table(ev_moves: pd.DataFrame) -> pd.DataFrame:
    """ev_moves: type, direction, m0 (signed Day-0 move vs SPY in x-normal units). Uncapped measured impact."""
    if ev_moves.empty:
        return pd.DataFrame()
    g = ev_moves.groupby(["type", "direction"])
    out = g.agg(n=("m0", "size"), median_abs_x=("m0", lambda s: float(np.median(np.abs(s)))),
                mean_signed_x=("m0", "mean"), share_same_way=("m0", lambda s: np.nan)).reset_index()
    for k, r in out.iterrows():
        s = ev_moves[(ev_moves["type"] == r["type"]) & (ev_moves["direction"] == r["direction"])]["m0"]
        out.loc[k, "share_same_way"] = float((s > 0).mean()) if r["direction"] == "up" else \
            float((s < 0).mean()) if r["direction"] == "down" else np.nan
    return out.round({"median_abs_x": 2, "mean_signed_x": 2, "share_same_way": 2}).sort_values(
        "median_abs_x", ascending=False).reset_index(drop=True)


# ---------------- 4) hand check ----------------
def check_sample(tags: pd.DataFrame, news: pd.DataFrame, n: int, seed: int = 7) -> pd.DataFrame:
    """Random sample for hand labels: AI columns plus empty human_type / human_direction."""
    m = tags.merge(news[["url", "title", "summary"]], on="url", how="left")
    s = m.sample(min(n, len(m)), random_state=seed)
    return s[["url", "ticker", "published", "title", "summary", "event_type", "direction"]].rename(
        columns={"event_type": "ai_type", "direction": "ai_direction"}).assign(human_type="", human_direction="")


def agreement(labelled: pd.DataFrame) -> dict:
    d = labelled[labelled["human_type"].astype(str).str.strip() != ""]
    if d.empty:
        return {"n": 0, "type_agree": np.nan, "direction_agree": np.nan}
    return {"n": len(d), "type_agree": round(float((d["ai_type"] == d["human_type"].str.strip()).mean()), 3),
            "direction_agree": round(float((d["ai_direction"] == d["human_direction"].str.strip()).mean()), 3)}
