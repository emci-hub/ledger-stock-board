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


def _stamp_col(news: pd.DataFrame, cfg: dict, al: dict | None = None, kinds: list | None = None) -> pd.Series:
    from . import league_live as LV
    rules, ir = LT.compile_rules(cfg), LT.info_rules(cfg)
    wt = set(cfg["league"]["anchor"]["live"].get("word_tickers", []))
    analyst = set(cfg["league"]["anchor"].get("analyst_types", []))
    out = []
    for t, h in zip(news["ticker"], news["headline"].fillna("")):
        if kinds is not None:
            kinds.append("")
        if al is not None and not LV.relevance(t, h, al, wt):
            out.append("off_topic")                                   # the headline never names this company
            continue
        ks = [] if LT.is_list(h) else LT.tag_headline(LV.focus(t, h, al, wt), rules)
        if ks:
            if kinds is not None:
                kinds[-1] = "analyst note" if set(ks) <= analyst else "event"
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
    res, cols, kind_cols = {}, {}, {}
    al_cfg = _cfg_with(cfg, True, True)
    al_cfg["league"]["anchor"]["live"]["relevance"] = True
    al = LV.aliases(root, al_cfg)
    for name, (e, i) in arms.items():
        kd: list = []
        s = _stamp_col(news, _cfg_with(cfg, e, i), al if "filter" in name else None, kd)
        cols[name] = s
        kind_cols[name] = pd.Series(kd, index=news.index)
        c = s.value_counts(normalize=True)
        res[name] = {k: float(c.get(k, 0.0)) for k in ("good", "bad", "mixed", "wait", "info", "untagged", "off_topic")}
    last = cols["same + wrong-company filter"]
    kind = kind_cols["same + wrong-company filter"]
    split = {st: {k: float(((last == st) & (kind == k)).mean()) for k in ("event", "analyst note")} for st in ("good", "bad", "mixed", "wait")}
    split["all real stamps"] = {k: float(((kind == k) & last.isin(["good", "bad", "mixed", "wait"])).mean()) for k in ("event", "analyst note")}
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
    return {"n": int(len(news)), "arms": res, "split": split, "by_tier_after": by_tier, "top_words_left": words.most_common(40), "top_pairs_left": grams.most_common(40), "sample": samp}


def md(r: dict) -> str:
    L = [f"# Headline stamp coverage on {r['n']:,} stored headlines ($0, keyword rules)", "", "| arm | good | bad | mixed | wait | info | untagged | off-topic |", "|---|---|---|---|---|---|---|---|"]
    for k, v in r["arms"].items():
        L.append(f"| {k} | " + " | ".join(f"{v[c]:.1%}" for c in ("good", "bad", "mixed", "wait", "info", "untagged", "off_topic")) + " |")
    L += ["", "Real stamps split (share of all headlines, after the wrong-company filter): event stamps = deals, results, guidance, legal, scheduled; analyst-note stamps = upgrade/downgrade/target moves only", "",
          "| stamp | event | analyst note |", "|---|---|---|"] + [f"| {st} | {v['event']:.2%} | {v['analyst note']:.2%} |" for st, v in r["split"].items()] + ["", "After widening, by tier:", ""]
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


def news_columns(root: Path, cfg: dict) -> pd.DataFrame:
    """Ticker-day counts of stamped headlines for the league heads (Amendment 15). Counted by the session each headline LANDS on, then moved one session later, so a day's row only holds news
    published before that day's open or on earlier days (no look-ahead). Columns: news_event_n_lag1 (event stamps), news_analyst_n_lag1 (analyst-note stamps), news_info_n_lag1."""
    from . import league_anchor as LA
    from . import league_live as LV
    news = LT.load_news(root)
    c = _cfg_with(cfg, True, True)
    c["league"]["anchor"]["live"]["relevance"] = True
    al = LV.aliases(root, c)
    kinds: list = []
    st = _stamp_col(news, c, al, kinds)
    kd = pd.Series(kinds, index=news.index)
    lab = pd.Series(np.where(st == "info", "info", np.where(st.isin(["good", "bad", "mixed", "wait"]), kd.replace("", "event"), "")), index=news.index)
    keep = news[lab != ""].assign(label=lab[lab != ""])
    rows = []
    for t, g in keep.groupby("ticker"):
        b = LA._bars(root, t)
        if b is None:
            continue
        for r in g.itertuples():
            d0 = LT.effective_day(r.time, b.index, cfg)
            if d0 is None:
                continue
            i = b.index.get_loc(d0)
            if i + 1 < len(b.index):
                rows.append({"ticker": t, "date": b.index[i + 1], "label": r.label})
    if not rows:
        return pd.DataFrame(columns=["ticker", "date", "news_event_n_lag1", "news_analyst_n_lag1", "news_info_n_lag1"])
    d = pd.DataFrame(rows)
    p = d.groupby(["ticker", "date", "label"]).size().unstack("label", fill_value=0).reset_index()
    for k in ("event", "analyst note", "info"):
        if k not in p:
            p[k] = 0
    return p.rename(columns={"event": "news_event_n_lag1", "analyst note": "news_analyst_n_lag1", "info": "news_info_n_lag1"})[["ticker", "date", "news_event_n_lag1", "news_analyst_n_lag1", "news_info_n_lag1"]]


def run_columns(root: Path, cfg: dict) -> str:
    cols = news_columns(root, cfg)
    p = root / cfg["league"]["out_dir"] / "anchor_columns.parquet"
    base = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["ticker", "date"])
    base = base.drop(columns=[c for c in cols.columns if c not in ("ticker", "date")], errors="ignore")
    base["date"] = pd.to_datetime(base["date"]) if len(base) else base["date"]
    out = base.merge(cols.assign(date=pd.to_datetime(cols["date"])), on=["ticker", "date"], how="outer") if len(base) else cols
    for c in cols.columns[2:]:
        out[c] = out[c].fillna(0)
    p.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(p, index=False)
    return f"news columns written into {p}: {len(cols):,} ticker-days with a stamped headline; columns {list(cols.columns[2:])}\n"
