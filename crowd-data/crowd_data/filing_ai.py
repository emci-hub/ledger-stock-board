"""8-K text -> AI bad-news label (Claude Haiku), replacing keyword severity as the E2 event label once it passes
the hand check. Driver Lab, dial driver_lab.filing_ai.enabled (default off).

Why: three rounds of keyword rules (2026-12-10) left 34% real at -2/-3: each fix exposed new boilerplate (bankruptcy
plans, bylaws, earnings-release footnotes about old events, "as you will recall", director bios). Reading for
"is this NEW, material bad news for the company?" is a language task, so one model reads the cached filing text
(filing_text cache_text) and returns a fixed-schema label. Labels come from TEXT only; the model is told not to use
what it knows happened later, and a leakage audit (agreement before vs after the model's training cutoff) is
required before any test uses these labels. Impact size is never asked: it is measured from prices later.
Stored in store/filings_ai/<TICKER>.parquet, keyed by accession + prompt_id (a prompt change = relabel, never silent).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import filing_text as FT
from .sources.sec_filings import read_filings

COLS = ["ticker", "accession", "filed", "items", "new_info", "category", "tone", "severity", "successor_named",
        "successor_type", "quote", "reason", "confidence", "material_negatives", "bad_severity", "chars_sent", "in_tokens", "out_tokens", "model", "prompt_id", "labelled_at"]
TONES = ["clear_bad", "mild_bad", "neutral_or_routine", "good", "mixed"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("filing_ai") or {}


def negatives_on(cfg: dict) -> bool:
    return bool((settings(cfg).get("negatives_list") or {}).get("enabled"))


def two_stage_on(cfg: dict) -> bool:
    return bool((settings(cfg).get("two_stage") or {}).get("enabled"))


def schema(cfg: dict) -> dict:
    sch = _schema(cfg)
    if two_stage_on(cfg):
        sch["required"].append("bad_severity")
        sch["properties"]["bad_severity"] = {"type": "string", "enum": list(settings(cfg)["two_stage"]["bins"])}
    if negatives_on(cfg):
        kinds = list(settings(cfg)["negatives_list"]["kinds"])
        sch["required"].append("material_negatives")
        sch["properties"]["material_negatives"] = {"type": "array", "items": {"type": "string", "enum": kinds}}
    return sch


def _schema(cfg: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": ["new_info", "category", "tone", "successor_named", "successor_type", "quote", "reason",
                         "confidence"],
            "properties": {
                "new_info": {"type": "boolean"},
                "successor_named": {"type": "string", "enum": ["yes", "no", "search", "not_an_exit"]},
                "successor_type": {"type": "string", "enum": ["internal", "external", "interim", "none"]},
                "category": {"type": "string", "enum": list(settings(cfg)["categories"])},
                "tone": {"type": "string", "enum": TONES},
                "quote": {"type": "string"},
                "reason": {"type": "string"},
                "confidence": {"type": "number"}}}


def system_prompt(cfg: dict) -> str:
    cats = ", ".join(settings(cfg)["categories"])
    return (
        "You label SEC Form 8-K filings for a research database. Read the filing text and judge it ONLY from what the "
        "text says, as an investor reading it on the filing date. Do not use anything you know about what happened "
        "to the company or its stock later.\n"
        "new_info: true only if the filing announces something NEW for this company. False for look-backs ('as "
        "previously disclosed'), boilerplate (bylaws, voting results, contract definitions such as 'cause', "
        "whistleblower carve-outs, risk-factor lists, bankruptcy-plan legal language), footnotes about old events, "
        "and routine items. Steps in an already-disclosed process (amended bankruptcy plans, court filings, settlement "
        "paperwork for a known lawsuit, progress updates) are not new unless the filing reveals a new outcome, such as "
        "a plan confirmed or rejected, or a settlement amount disclosed for the first time.\n"
        f"category: one of {cats}. Officer exits: *_SURPRISE = effective immediately or within weeks, moved aside to "
        "an 'advisor' role, or right after weak results; *_PLANNED = a retirement or handoff announced months ahead. "
        "CEO / CFO means the company's own top CEO or CFO; a division head, controller or other officer is "
        "OTHER_EXEC_EXIT; board members are DIRECTOR_CHANGE. ROUTINE = vote results, bylaws, pay paperwork.\n"
        "successor_named / successor_type: for an officer exit, whether the filing names a successor (yes, no, a "
        "search is under way) and whether that person is internal, external or interim; not_an_exit / none otherwise.\n"
        "tone: clear_bad = material bad news a typical investor would sell on (e.g. guidance cut, restatement, "
        "bankruptcy filing, regulator action, CEO or CFO pushed out, big lawsuit loss, new export ban hitting revenue); "
        "mild_bad = negative but minor (a surprise exit of another senior officer, a new settlement cost, an auditor "
        "dismissed); neutral_or_routine = includes planned exits, director changes and routine updates, which are "
        "tracked by category, not called bad; good; mixed = clearly both. Judge what is NEW in this filing: an "
        "amended plan in an ongoing bankruptcy, or an update in a known case, is not new bad news. Separation or pay "
        "terms for an exit announced in an earlier filing are not new. A change in how results are presented (a new "
        "non-GAAP method, a segment re-cut) is routine.\n"
        "Earnings reports: look past the headline. Bad news about the road ahead outranks a strong past quarter: "
        "next-quarter or full-year guidance below the quarter just reported or below the prior guide, a large "
        "impairment or write-down, or a segment turning to losses make the tone mild_bad (clear_bad if full-year "
        "guidance is cut or withdrawn), even next to record results. Use mixed only when a material forward-looking "
        "positive offsets it in the same filing.\n"
        + (("material_negatives: list EVERY new, material negative in the filing, even when the headline is good "
            "and even if you call the tone mixed or good: " + ", ".join(settings(cfg)["negatives_list"]["kinds"]) +
            ". Material = a typical investor would notice it on the day. List only what is NEW in this filing: a decline "
            "the filing calls in line with the prior outlook, a trend or plan already disclosed, or a charge announced "
            "before is not listed; list a charge only when the filing presents it as new and significant. "
            "Leave out costs that were already announced "
            "or reserved, routine deal expenses, a planned auditor rotation, planned exits with a named successor, "
            "and anything the filing says is unchanged. Empty list if there is none.\n") if negatives_on(cfg) else "")
        + (("bad_severity: grade how bad the NEW negative news is: none; watch = ordinary weather (a slump, a "
            "decline in line with the outlook, small margin pressure, a routine exit); moderate = a real but contained "
            "surprise; high = a surprise a typical investor would sell on (guidance cut or withdrawn, a large new "
            "charge or write-down, material weakness, cash or debt stress, a new legal or regulatory hit, a CEO or CFO "
            "pushed out). A loss or charge from the company's own chosen sale, exit or restructuring plan is moderate "
            "at most; an officer exit with a named successor is watch at most; a step in an already-known case "
            "(settlement of a known lawsuit, a further notice on filings already known to be late) is moderate at "
            "most. confidence is your confidence in this grade.\n") if two_stage_on(cfg) else "")
        + "quote: copy at most 30 words from the text that support your label.\n"
        "reason: one short sentence. confidence: 0 to 1.\n"
        "Do not estimate how much the stock will move.")


def prompt_id(cfg: dict) -> str:
    S = settings(cfg)
    blob = json.dumps({"p": system_prompt(cfg), "s": schema(cfg), "m": S["model"], "c": S["max_chars"]}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:10]


def severity_two_stage(lab: dict, cfg: dict) -> float:
    """Two-stage rule (emci 17:42Z): only an event bin (high) at or above min_confidence is a bad-news event; watch /
    moderate rows are kept in the label store but get no severity (no event object). Precision over recall."""
    T = settings(cfg)["two_stage"]
    if not lab.get("new_info"):
        return np.nan
    if lab.get("bad_severity") in set(T["event_bins"]) and float(lab.get("confidence") or 0) >= float(T["min_confidence"]):
        return float(T["event_severity"])
    v = (settings(cfg).get("severity_of_tone") or {}).get(lab.get("tone"))
    return float(v) if v is not None and v > 0 else np.nan     # good news keeps its sign; mild bad never an event


def severity_of(tone: str, new_info: bool, cfg: dict, negatives=None) -> float:
    """tone -> severity via config (not new info = null). Size is measured later, never asked of the model.
    negatives_list dial: a filing that lists a material negative is at least negatives_severity, whatever the tone
    (exam 3: 9 of 11 misses were bad news the model saw, then called 'mixed')."""
    if not new_info:
        return np.nan
    v = (settings(cfg).get("severity_of_tone") or {}).get(tone)
    v = float(v) if v is not None else np.nan
    NL = settings(cfg).get("negatives_list") or {}
    fk = NL.get("floor_kinds")
    if negatives_on(cfg) and negatives and fk is not None:      # only surprise-type kinds lift the floor
        negatives = [k for k in negatives if k in set(fk)]
    if negatives_on(cfg) and negatives:
        floor = float(NL["negatives_severity"])
        v = floor if not v == v or v > floor else v
    return v


def order_docs(docs, primary: str | None, cfg: dict):
    """8-K first, then the press release (EX-99), other exhibits, and contracts / bylaws (EX-10, EX-3, EX-4) last, so
    the max_chars cut never drops the news behind a pay agreement (fresh exam 2026-12-10: BA, HON CFO swaps)."""
    S = settings(cfg)
    first = re.compile(S.get("doc_order_first") or "$^", re.I)
    last = re.compile(S.get("doc_order_last") or "$^", re.I)

    def rank(nd):
        n = nd[0] or ""
        if primary and n == primary:
            return 0
        if first.search(n):
            return 1
        if last.search(n):
            return 3
        return 2
    return sorted(docs, key=rank)


def filing_text_for(docs, items: str, max_chars: int) -> str:
    """Documents in order (order_docs first), cut to max_chars (8-K news sits at the top of the cover/press release)."""
    body = "\n\n".join(f"[{n}]\n{t}" for n, t in docs if t)
    return f"8-K items: {items}\n\n{body[:max_chars]}"


def make_call(cfg: dict):
    """Real Claude call (anthropic SDK; key via env or `ant auth login`, never stored or printed).
    Returns call(ticker, filed, text) -> dict or None (refusal / not finished)."""
    import anthropic
    S = settings(cfg)
    client = anthropic.Anthropic()
    sysp, sch = system_prompt(cfg), schema(cfg)
    gap = 1.0 / max(1, S["max_per_second"])

    def call(ticker: str, filed: str, text: str) -> dict | None:
        time.sleep(gap)
        r = client.messages.create(
            model=S["model"], max_tokens=S["max_tokens"],
            system=[{"type": "text", "text": sysp, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": S["effort"], "format": {"type": "json_schema", "schema": sch}},
            messages=[{"role": "user", "content": f"Company ticker: {ticker}\nFiling date: {filed}\n\n{text}"}])
        if r.stop_reason != "end_turn":
            return None
        out = next((b.text for b in r.content if b.type == "text"), None)
        if not out:
            return None
        lab = json.loads(out)
        u = getattr(r, "usage", None)                   # measured tokens, for the cost per 1,000 filings
        if u is not None:
            lab["_in"] = int((u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
                             + (getattr(u, "cache_creation_input_tokens", 0) or 0))
            lab["_out"] = int(u.output_tokens or 0)
        return lab

    return call


def read_labels(root: Path, ticker: str) -> pd.DataFrame | None:
    p = root / "store" / "filings_ai" / f"{ticker}.parquet"
    return pd.read_parquet(p) if p.exists() else None


def candidates(cfg: dict, root: Path, ticker: str) -> pd.DataFrame:
    """Scored 8-Ks (current filing_text rules) to label: all of them, or only those with a negative keyword hit."""
    sc = FT.read_text_scores(root, ticker)
    if sc is None or not len(sc):
        return pd.DataFrame(columns=["accession", "filed", "items", "severity"])
    sc = sc[sc["rules_id"] == FT.rules_id(cfg)]
    if settings(cfg).get("candidates") == "negative_hits":
        sc = sc[sc["severity"] < 0]
    return sc.reset_index(drop=True)


def label(cfg: dict, root: Path, call, tickers: list[str], limit: int | None = None, log=print,
          gold: pd.DataFrame | None = None, start: str | None = None, end: str | None = None) -> dict:
    """Label not-yet-labelled candidate 8-Ks from CACHED text only (no SEC calls). Saved every save_every filings.
    gold = only filings matching these (ticker, filed, items) rows: the hand-check exam, run first."""
    S = settings(cfg)
    pid = prompt_id(cfg)
    out_dir = root / "store" / "filings_ai"
    out_dir.mkdir(parents=True, exist_ok=True)
    every = int(S.get("save_every") or 25)
    res = {}
    for t in tickers:
        cand = candidates(cfg, root, t)
        if gold is not None:
            days = set(pd.to_datetime(gold.loc[gold["ticker"] == t, "filed"]).dt.date.astype(str))
            cand = cand[[str(pd.Timestamp(f).date()) in days for f in cand["filed"]]]
        if start or end:                                # e.g. the calendar pilot year only
            f = pd.to_datetime(cand["filed"])
            cand = cand[(f >= pd.Timestamp(start or "1900-01-01")) & (f <= pd.Timestamp(end or "2100-01-01"))]
        old = read_labels(root, t)
        keep = old.reset_index(drop=True) if old is not None and len(old) else None   # every prompt version is kept
        done = set(keep.loc[keep["prompt_id"] == pid, "accession"]) if keep is not None else set()
        fil = read_filings(root, t)
        prim = dict(zip(fil["accession"].astype(str), fil["primary_doc"])) if fil is not None and "primary_doc" in fil else {}
        todo = cand[~cand["accession"].isin(done)]
        if limit is not None:
            todo = todo.head(limit)
        rows, failed, nocache = [], 0, 0

        def save():
            new = pd.DataFrame(rows, columns=COLS)
            allr = pd.concat([keep, new], ignore_index=True) if keep is not None and len(keep) and len(new) else (
                keep if keep is not None and len(keep) else new)
            tmp = out_dir / f"{t}.parquet.tmp"
            allr.to_parquet(tmp, index=False)
            tmp.replace(out_dir / f"{t}.parquet")
            return allr

        for r in todo.itertuples(index=False):
            docs = FT._read_cache(root, t, str(r.accession))
            if docs is None:
                nocache += 1
                continue
            text = filing_text_for(order_docs(docs, prim.get(str(r.accession)), cfg), r.items, int(S["max_chars"]))
            filed = str(pd.Timestamp(r.filed).date())
            try:
                lab = call(t, filed, text)
            except Exception as e:  # noqa: BLE001 - one filing failing never stops the rest
                failed += 1
                log(f"{t} {r.accession}: FAILED {str(e)[:120]}")
                continue
            if not lab or lab.get("tone") not in TONES:
                failed += 1
                continue
            rows.append({"ticker": t, "accession": str(r.accession), "filed": r.filed, "items": r.items,
                         "new_info": bool(lab["new_info"]), "category": lab["category"], "tone": lab["tone"],
                         "severity": (severity_two_stage(lab, cfg) if two_stage_on(cfg) else
                                      severity_of(lab["tone"], bool(lab["new_info"]), cfg, lab.get("material_negatives"))),
                         "bad_severity": lab.get("bad_severity"),
                         "material_negatives": ";".join(lab.get("material_negatives") or []) or None,
                         "successor_named": lab.get("successor_named"), "successor_type": lab.get("successor_type"),
                         "quote": str(lab["quote"])[:400], "reason": str(lab["reason"])[:300],
                         "confidence": float(lab["confidence"]), "chars_sent": len(text),
                         "in_tokens": lab.get("_in"), "out_tokens": lab.get("_out"), "model": S["model"],
                         "prompt_id": pid, "labelled_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            if len(rows) % every == 0:
                save()
        allr = save()
        res[t] = {"labelled": len(rows), "failed": failed, "not_cached": nocache, "total": len(allr),
                  "chars": int(sum(r["chars_sent"] for r in rows)),
                  "in_tokens": int(sum(r["in_tokens"] or 0 for r in rows)),
                  "out_tokens": int(sum(r["out_tokens"] or 0 for r in rows))}
        log(f"{t}: {len(rows)} labelled ({failed} failed, {nocache} not cached), {len(allr)} total")
    return res


def gold_agreement(labels: pd.DataFrame, gold: pd.DataFrame) -> dict:
    """gold: ticker, filed, real_bad (1/0) from the hand check (items optional, for reading only). Matched on ticker +
    filing DAY (events are day-level): AI says bad when any of that day's filings has severity < 0.
    Returns n, agreement, precision, recall, unmatched, rows."""
    lab = labels.copy()
    lab["filed"] = pd.to_datetime(lab["filed"]).dt.date.astype(str)
    lab = lab.sort_values("severity", na_position="last").drop_duplicates(["ticker", "filed"])   # most negative first
    g = gold.copy()
    g["filed"] = pd.to_datetime(g["filed"]).dt.date.astype(str)
    m = g.merge(lab.drop(columns=["items"], errors="ignore"), on=["ticker", "filed"], how="left")
    m["ai_bad"] = m["severity"].lt(0).astype(int)
    m["matched"] = m["tone"].notna()
    mm = m[m["matched"]]
    if not len(mm):
        return {"n": 0, "agreement": np.nan, "precision": np.nan, "recall": np.nan, "unmatched": len(m), "rows": m}
    tp = int(((mm["ai_bad"] == 1) & (mm["real_bad"] == 1)).sum())
    fp = int(((mm["ai_bad"] == 1) & (mm["real_bad"] == 0)).sum())
    fn = int(((mm["ai_bad"] == 0) & (mm["real_bad"] == 1)).sum())
    return {"n": len(mm), "agreement": float((mm["ai_bad"] == mm["real_bad"]).mean()),
            "precision": tp / (tp + fp) if tp + fp else np.nan, "recall": tp / (tp + fn) if tp + fn else np.nan,
            "unmatched": int((~m["matched"]).sum()), "rows": m}


def shock_x(root: Path, ticker: str, days: pd.Series, bench: str = "SPY", norm_days: int = 60) -> pd.Series:
    """Most negative excess move vs the benchmark on the filing day or the next trading day (after-close filings land
    on the next day), in x-normal units (average |excess| over norm_days BEFORE). Used ONLY to choose which filings go
    into an exam (bad news is rare); the label itself is read from the text, never from the move. NaN = no prices."""
    from .spill_days import _closes
    s, b = _closes(root, ticker), _closes(root, bench)
    if s is None or b is None:
        return pd.Series(np.nan, index=days.index)
    ex = (s.pct_change() - b.pct_change()).dropna()
    norm = ex.abs().rolling(norm_days, min_periods=20).mean().shift(1)
    xn = ex / norm
    out = []
    for d in pd.to_datetime(days):
        i = xn.index.searchsorted(d)
        w = xn.iloc[i:i + 2]
        out.append(float(w.min()) if len(w) and w.notna().any() else np.nan)
    return pd.Series(out, index=days.index)


def fresh_sample(cfg: dict, root: Path, tickers: list[str], gold: pd.DataFrame | None, n: int = 60,
                 seed: int = 20261211, neg_share: float = 0.5, shock_share: float = 0.0, shock_min_x: float = -2.0,
                 exclude: set | None = None) -> pd.DataFrame:
    """A NEW exam: random cached 8-Ks not in the gold set (nor in `exclude`, filing days used by earlier exams).
    shock_share of it comes from filings followed by a big down move (<= shock_min_x normal days; bad news is rare,
    this is how an exam reaches enough real cases), then neg_share from filings with a negative keyword hit, the rest
    at random. Returned with a neutral excerpt (the item text, never the AI's label, quote or the move) so the hand
    check is blind."""
    frames = []
    gdays = set(exclude or ())
    if gold is not None:
        gdays |= set(zip(gold["ticker"], pd.to_datetime(gold["filed"]).dt.date.astype(str)))
    for t in tickers:
        sc = FT.read_text_scores(root, t)
        if sc is None or not len(sc):
            continue
        sc = sc[sc["rules_id"] == FT.rules_id(cfg)].copy()
        sc["day"] = pd.to_datetime(sc["filed"]).dt.date.astype(str)
        sc = sc[[(t, d) not in gdays for d in sc["day"]]]
        if shock_share > 0 and len(sc):
            sc["shock_x"] = shock_x(root, t, sc["day"])
        frames.append(sc)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    day_urls = df.groupby(["ticker", "day"])["url"].agg(lambda u: " | ".join(str(x) for x in u))
    df = df.drop_duplicates(["ticker", "day"])          # one filing day = one exam row (labels are day-level)
    s = pd.DataFrame()
    if shock_share > 0 and "shock_x" in df:
        pool = df[df["shock_x"] <= shock_min_x]
        s = pool.sample(min(int(round(n * shock_share)), len(pool)), random_state=seed)
        df = df.drop(s.index)
    left = n - len(s)
    neg = df[df["severity"] < 0]
    rest = df[~(df["severity"] < 0)]
    a = neg.sample(min(int(round(left * neg_share)), len(neg)), random_state=seed)
    b = rest.sample(min(left - len(a), len(rest)), random_state=seed)
    extra = neg.drop(a.index).sample(min(left - len(a) - len(b), len(neg) - len(a)), random_state=seed)   # one side short
    pick = pd.concat([s, a, b, extra])
    out = []
    for r in pick.sort_values(["ticker", "filed"]).itertuples(index=False):
        docs = FT._read_cache(root, r.ticker, str(r.accession)) or []
        text = " ".join(x for _, x in docs[:1])
        i = text.lower().find("item ")
        j = next((m for m in range(i + 5, min(len(text), i + 400)) if text[m:m + 1].isdigit()), -1) if i >= 0 else -1
        start = i if j >= 0 else 0
        out.append({"ticker": r.ticker, "filed": r.day, "items": r.items,
                    "url": day_urls.get((r.ticker, r.day), r.url),   # every filing that day: the label is day-level
                    "excerpt": text[start:start + 700].strip(), "real_bad": None, "buried": None})
    return pd.DataFrame(out)


def cost_per_1000(cfg: dict, in_tokens: int, out_tokens: int, n: int) -> dict:
    """Measured tokens per filing -> USD per 1,000 filings at the configured model's list price (None = price unknown)."""
    S = settings(cfg)
    pin = (S.get("price_in_per_mtok") or {}).get(S["model"])
    pout = (S.get("price_out_per_mtok") or {}).get(S["model"])
    if not n or pin is None or pout is None:
        return {"usd_per_1000": None, "in_per_filing": in_tokens / n if n else None, "out_per_filing": out_tokens / n if n else None}
    usd = (in_tokens * pin + out_tokens * pout) / 1e6 / n * 1000
    return {"usd_per_1000": round(usd, 2), "in_per_filing": round(in_tokens / n), "out_per_filing": round(out_tokens / n)}


def gate(cfg: dict, r: dict, gold: pd.DataFrame) -> dict:
    """Exam gate: enough real bad cases, precision and recall each at their bar (agreement is reported, never the gate).
    Buried bad news (charges / write-downs inside otherwise-good reports, hand column `buried` = 1) gets its own line."""
    G = settings(cfg).get("gate") or {}
    rows = r["rows"]
    mm = rows[rows["matched"]] if len(rows) else rows
    n_bad = int(mm["real_bad"].sum()) if len(mm) else 0
    ok = (n_bad >= G.get("min_real_bad", 20) and r["precision"] == r["precision"] and r["recall"] == r["recall"]
          and r["precision"] >= G.get("min_precision", 0.75) and r["recall"] >= G.get("min_recall", 0.8))
    out = {"n_bad": n_bad, "pass": bool(ok), "buried_n": None, "buried_caught": None}
    if "buried" in mm and mm["buried"].notna().any():
        b = mm[(mm["buried"].fillna(0).astype(int) == 1) & (mm["real_bad"] == 1)]
        out["buried_n"], out["buried_caught"] = len(b), int(b["ai_bad"].sum())
    return out
