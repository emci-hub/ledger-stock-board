"""Keyword-type coverage study (Amendment 14, emci 2026-12-14): how many stored headlines get NO stamp, before and after widening the types. $0, stored data only.
Also dumps a seeded random sample per tier (n each) so a human can check tier + stamp by eye."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_tags as LT
from . import league_tiers as TI


def _cfg_with(cfg: dict, extra: bool, info: bool) -> dict:
    import copy
    c = copy.deepcopy(cfg)
    live = c["league"]["anchor"].setdefault("live", {})
    live["extra_types"], live["info_types"] = extra, info
    return c


def _stamp_col(news: pd.DataFrame, cfg: dict, al: dict | None = None) -> pd.Series:
    from . import league_live as LV
    rules, ir = LT.compile_rules(cfg), LT.info_rules(cfg)
    wt = set(cfg["league"]["anchor"]["live"].get("word_tickers", []))
    out = []
    for t, h in zip(news["ticker"], news["headline"].fillna("")):
        if al is not None and not LV.relevance(t, h, al, wt):
            out.append("off_topic")                                   # the headline never names this company
            continue
        ks = LT.tag_headline(h, rules)
        if ks:
            signs = {int(rules[k][0]) for k in ks if rules[k][0] != 0}
            out.append("wait" if not signs else ("mixed" if len(signs) > 1 else ("good" if signs == {1} else "bad")))
        else:
            out.append("info" if LT.info_kind(h, ir) else "untagged")
    return pd.Series(out, index=news.index)


def study(root: Path, cfg: dict, n_per_tier: int = 100, seed: int = 7) -> dict:
    news = LT.load_news(root)
    TR = TI.compile_rules(cfg)
    tier = [TI.tier_of(r.headline, getattr(r, "source", ""), getattr(r, "url", ""), TR)[0] for r in news.itertuples()]
    news = news.assign(tier=tier)
    from . import league_live as LV
    arms = {"before (base keywords)": (False, False), "plus deal/results types": (True, False), "plus deal/results + info types": (True, True), "same + wrong-company filter": (True, True)}
    res, cols = {}, {}
    al_cfg = _cfg_with(cfg, True, True)
    al_cfg["league"]["anchor"]["live"]["relevance"] = True
    al = LV.aliases(root, al_cfg)
    for name, (e, i) in arms.items():
        s = _stamp_col(news, _cfg_with(cfg, e, i), al if "filter" in name else None)
        cols[name] = s
        c = s.value_counts(normalize=True)
        res[name] = {k: float(c.get(k, 0.0)) for k in ("good", "bad", "mixed", "wait", "info", "untagged", "off_topic")}
    last = cols["same + wrong-company filter"]
    left = news.loc[last == "untagged", "headline"].fillna("").str.lower()
    words = Counter(w for h in left for w in set(re.findall(r"[a-z']{4,}", h)))
    grams = Counter(g for h in left for g in set(" ".join(p) for p in zip(*(lambda t: (t, t[1:]))(re.findall(r"[a-z']{3,}", h)))))
    by_tier = {t: {k: float((last[news["tier"] == t] == k).mean()) for k in ("good", "bad", "mixed", "wait", "info", "untagged", "off_topic")} for t in sorted(news["tier"].unique())}
    rng = np.random.default_rng(seed)
    samp = []
    for t, g in news.groupby("tier"):
        pick = g.iloc[rng.choice(len(g), size=min(n_per_tier, len(g)), replace=False)]
        for r in pick.itertuples():
            samp.append({"tier": t, "ticker": r.ticker, "stamp": last.loc[r.Index], "source": getattr(r, "source", ""), "headline": str(r.headline)[:160]})
    for st in ("good", "bad", "mixed", "wait"):                       # precision check: sample drawn BY STAMP (after the wrong-company filter), so every real stamp is judged
        g = news[last == st]
        if len(g):
            pick = g.iloc[rng.choice(len(g), size=min(n_per_tier, len(g)), replace=False)]
            for r in pick.itertuples():
                samp.append({"tier": f"stamp:{st}", "ticker": r.ticker, "stamp": st, "source": getattr(r, "source", ""), "headline": str(r.headline)[:160], "tier_of": r.tier})
    return {"n": int(len(news)), "arms": res, "by_tier_after": by_tier, "top_words_left": words.most_common(40), "top_pairs_left": grams.most_common(40), "sample": samp}


def md(r: dict) -> str:
    L = [f"# Headline stamp coverage on {r['n']:,} stored headlines ($0, keyword rules)", "", "| arm | good | bad | mixed | wait | info | untagged | off-topic |", "|---|---|---|---|---|---|---|---|"]
    for k, v in r["arms"].items():
        L.append(f"| {k} | " + " | ".join(f"{v[c]:.1%}" for c in ("good", "bad", "mixed", "wait", "info", "untagged", "off_topic")) + " |")
    L += ["", "After widening, by tier:", ""]
    for t, v in r["by_tier_after"].items():
        L.append(f"- tier {t}: " + ", ".join(f"{c} {v[c]:.1%}" for c in ("good", "bad", "mixed", "wait", "info", "untagged", "off_topic")))
    L += ["", "Most common words left untagged: " + ", ".join(f"{w} ({c})" for w, c in r["top_words_left"]), "", "Most common pairs left untagged: " + ", ".join(f"{w} ({c})" for w, c in r["top_pairs_left"]), ""]
    return "\n".join(L)


def sample_md(r: dict) -> str:
    L = ["# Hand-check sample (seeded, by tier). Mark each: tier right? stamp right?", ""]
    cur = None
    for i, s in enumerate(r["sample"], 1):
        if s["tier"] != cur:
            cur = s["tier"]
            L += ["", f"## tier {cur}", ""]
        L.append(f"{i}. [{s['ticker']}] ({s['stamp']}; {s['source']}) {s['headline']}")
    return "\n".join(L) + "\n"


def run(root: Path, cfg: dict, n_per_tier: int = 100) -> str:
    r = study(root, cfg, n_per_tier)
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "types_sample.md").write_text(sample_md(r), encoding="utf-8")
    (out / "types_report.md").write_text(md(r), encoding="utf-8")
    return md(r) + f"\nSample of {len(r['sample'])} headlines written to {out / 'types_sample.md'}\n"
