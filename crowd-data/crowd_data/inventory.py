"""Free, read-only inventory of what we already hold: cached filings, reader labels by version / tier / category,
and exactly why a cached filing has no label under the current reader version. Reads parquet only; no SEC call, no AI."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import filing_ai as FA


def run(cfg: dict, root: Path) -> dict:
    pid = FA.prompt_id(cfg)
    texts = root / "store" / "filings_text"
    cached = {}                                           # ticker -> accessions with cached raw text
    for d in sorted((texts / "raw").glob("*")) if (texts / "raw").exists() else []:
        cached[d.name] = {p.name.split(".")[0] for p in d.glob("*.json.gz")}
    burned = set()
    bp = root / "store" / "corpus" / "burned.parquet"
    if bp.exists():
        b = pd.read_parquet(bp)
        burned = set(zip(b.get("ticker", []), b.get("accession", []))) if "accession" in b else set()
    lab_rows, per_t = [], {}
    for p in sorted((root / "store" / "filings_ai").glob("*.parquet")):
        d = pd.read_parquet(p)
        d["ticker"] = p.stem
        lab_rows.append(d)
    labs = pd.concat(lab_rows, ignore_index=True) if lab_rows else pd.DataFrame(columns=FA.COLS)
    cur = labs[labs["prompt_id"] == pid] if len(labs) else labs
    tier = "cascade_tier" if "cascade_tier" in cur and cur["cascade_tier"].notna().any() else "tier"
    out = {"prompt_id": pid, "tickers_cached": len(cached), "filings_cached": sum(len(v) for v in cached.values()),
           "labelled_any_version": int(labs["accession"].nunique()) if len(labs) else 0,
           "labelled_current_version": int(cur["accession"].nunique()) if len(cur) else 0,
           "by_version": labs.groupby("prompt_id")["accession"].nunique().to_dict() if len(labs) else {},
           "tier_col": tier, "by_tier": cur[tier].fillna("none").value_counts().to_dict() if len(cur) else {},
           "by_category_confirmed_watch": {}, "unlabelled": {}}
    cw = cur[cur[tier].isin(["confirmed", "watch"])] if len(cur) else cur
    if len(cw):
        out["by_category_confirmed_watch"] = {c: g[tier].value_counts().to_dict() for c, g in cw.groupby(cw["category"].fillna("?"))}
    have_cur = set(cur["accession"]) if len(cur) else set()
    have_any = set(labs["accession"]) if len(labs) else set()
    reasons = {"labelled_under_older_version_only": 0, "held_back_burned_or_blind": 0, "never_read_by_reader": 0,
               "not_a_candidate_8k_under_current_rules": 0}
    for t, accs in cached.items():
        sc = FT_scores(root, t)
        cand = set(FA.candidates(cfg, root, t)["accession"]) if sc else set()
        for a in accs:
            if a in have_cur:
                continue
            if a in have_any:
                reasons["labelled_under_older_version_only"] += 1
            elif (t, a) in burned:
                reasons["held_back_burned_or_blind"] += 1
            elif a in cand:
                reasons["never_read_by_reader"] += 1
            else:
                reasons["not_a_candidate_8k_under_current_rules"] += 1
    out["unlabelled"] = reasons
    # AI-race-era view (emci 2026-12-11): per AI ticker x tier counts since race_start, and unlabelled cached filings by ticker
    from . import corpus as CORPUS
    ai = set(CORPUS.ai_race_tickers(cfg))
    start = pd.Timestamp(cfg["driver_lab"]["event_objects"]["race_start"])
    if len(cur):
        c2 = cur[cur["ticker"].isin(ai)].copy()
        c2["filed"] = pd.to_datetime(c2["filed"])
        c2["era"] = ["ai_race" if f >= start else "pre_race" for f in c2["filed"]]
        out["ai_labelled_by_era_tier"] = {f"{e}/{t}": int(n) for (e, t), n in c2.groupby(["era", c2[tier].fillna("none")]).size().items()}
        out["ai_pool_tier_ai_race"] = {}
        pools = cfg["driver_lab"]["event_objects"]["pools"]
        c3 = c2[(c2["era"] == "ai_race") & c2[tier].isin(["confirmed", "watch"])]
        for _, r in c3.iterrows():
            pool = next((k for k, v in pools.items() if r["category"] in v), "OTHER")
            k = f"{pool}/{r[tier]}"
            out["ai_pool_tier_ai_race"][k] = out["ai_pool_tier_ai_race"].get(k, 0) + 1
        out["ai_ticker_confirmed_watch_ai_race"] = c3.groupby("ticker")[tier].value_counts().unstack(fill_value=0).to_dict("index")
    un = {}
    for t, accs in cached.items():
        if t in ai:
            n = len([a for a in accs if a not in have_cur])
            if n:
                un[t] = n
    out["ai_unlabelled_cached_by_ticker"] = un
    out["unlabelled"]["total"] = sum(reasons.values())
    return out


def FT_scores(root: Path, t: str):
    from . import filing_text as FT
    return FT.read_text_scores(root, t) is not None
