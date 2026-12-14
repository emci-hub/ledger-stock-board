"""Real / reported / rumor tiers by keyword and outlet rules (ANCHOR-PREREG Amendment 10). Free, no model. Tiers are a sorting aid you can check by eye, not truth."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["tiers"]


def compile_rules(cfg: dict) -> dict:
    S = settings(cfg)
    c = lambda k: [re.compile(p, re.I) for p in S[k]]
    return {"confirm": c("confirm_patterns"), "rumor": c("rumor_patterns"), "reporting": c("reporting_patterns"), "datepaper": c("date_or_paper_words"), "scheduled": c("scheduled_patterns"), "unnamed": c("unnamed_source_patterns"), "notconf": c("not_confirmation_patterns"),
            "primary": [x.lower() for x in S["primary_sources"]], "reputable": [x.lower() for x in S["reputable_sources"]], "social": [x.lower() for x in S["social_sources"]]}


def _host(url) -> str:
    try:
        return urlparse(str(url or "")).netloc.lower()
    except ValueError:
        return ""


def source_class(source, url, R: dict) -> str:
    s = f"{str(source or '').lower()} {_host(url)}"
    for name in ("primary", "social", "reputable"):             # social is checked before reputable so an aggregator that quotes a wire is not promoted
        if any(k in s for k in R[name]):
            return name
    return "unlisted"


def tier_of(headline, source, url, R: dict) -> tuple[str, str]:
    """(tier, why). Tiers: 1 real, 2 reported, 3 rumor, 'untiered'. Precedence: scheduled event / primary source > tier 1 confirmation > tier 3 rumor wording > tier 2 reputable reporting > untiered."""
    h = str(headline or "")
    sc = source_class(source, url, R)
    if sc == "primary":
        return "1", "primary source"
    if any(p.search(h) for p in R["scheduled"]) and not any(p.search(h) for p in R["unnamed"]):
        return "1", "scheduled event (date/paper beats soft wording)"
    conf = any(p.search(h) for p in R["confirm"]) and not any(p.search(h) for p in R["notconf"])
    rum = any(p.search(h) for p in R["rumor"])
    paper = any(p.search(h) for p in R["datepaper"])
    if conf and not (rum and not paper):
        return "1", "confirmation wording"
    if rum or sc == "social":
        if sc == "reputable" and paper and rum:
            return "2", "reputable outlet, unnamed-source wording but a date/paper word"
        return "3", "rumor wording" if rum else "social / unvetted source"
    if sc == "reputable" and any(p.search(h) for p in R["reporting"]):
        return "2", "reputable outlet reporting"
    return "untiered", "no rule placed it" + ("" if sc != "unlisted" else " (source not in any list)")


def tier_news(news: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    R = compile_rules(cfg)
    rows = [tier_of(h, s, u, R) for h, s, u in zip(news["headline"], news.get("source", [None] * len(news)), news.get("url", [None] * len(news)))]
    out = news.copy()
    out["tier"], out["why"] = [r[0] for r in rows], [r[1] for r in rows]
    out["source_class"] = [source_class(s, u, R) for s, u in zip(news.get("source", [None] * len(news)), news.get("url", [None] * len(news)))]
    return out


def dose_weight(tier: str, cfg: dict) -> float:
    S = settings(cfg)
    if not S.get("apply"):
        return 1.0                                       # dial OFF: nothing changes
    return float(S["dose"].get(int(tier), 0.0)) if tier in ("1", "2", "3") else 0.0


def shadow_weight(tier: str, cfg: dict) -> float:
    """The weight the dial WOULD give (shadow mode shows it without changing any number)."""
    S = settings(cfg)
    return float(S["dose"].get(int(tier), 0.0)) if tier in ("1", "2", "3") else 0.0


def audit(news: pd.DataFrame, cfg: dict, seed: int = 20261214) -> dict:
    S = settings(cfg)
    t = tier_news(news, cfg)
    n = len(t)
    share = t["tier"].value_counts().reindex(["1", "2", "3", "untiered"]).fillna(0).astype(int)
    mix = t.groupby(["source", "tier"]).size().unstack(fill_value=0).reindex(columns=["1", "2", "3", "untiered"], fill_value=0)
    mix["total"] = mix.sum(axis=1)
    mix = mix.sort_values("total", ascending=False).head(int(S["top_sources"])).reset_index()
    ex = {k: t[t["tier"] == k].sample(min(int(S["examples_per_tier"]), int((t["tier"] == k).sum())), random_state=seed)[["time", "ticker", "source", "headline", "why"]] for k in ("1", "2", "3", "untiered")}
    return {"headlines": n, "share": {k: round(float(v) / n, 3) if n else 0.0 for k, v in share.items()}, "counts": {k: int(v) for k, v in share.items()},
            "source_class_share": {k: round(float(v) / n, 3) for k, v in t["source_class"].value_counts().items()} if n else {}, "sources": mix, "examples": ex,
            "unlisted_top": t[t["source_class"] == "unlisted"]["source"].value_counts().head(15).to_dict(), "dial_apply": bool(S.get("apply"))}


def report_md(a: dict) -> str:
    f = lambda d: "```\n" + d.to_string(index=False, max_colwidth=110) + "\n```"
    L = ["# Real vs reported vs rumor (keyword + outlet rules, $0; a sorting aid to check by eye)", "",
         f"Stored headlines: {a['headlines']}. Share by tier: {a['share']} (counts {a['counts']}). Dose wiring dial `tiers.apply` is {'ON' if a['dial_apply'] else 'OFF (nothing changes yet)'}.",
         f"Outlet classes (primary / reputable / social / unlisted): {a['source_class_share']}", f"Most common outlets not in any list: {a['unlisted_top']}", "", "## Outlets and how their headlines sorted", f(a["sources"])]
    for k, name in (("1", "Tier 1 real / scheduled"), ("2", "Tier 2 reported"), ("3", "Tier 3 rumor"), ("untiered", "Untiered (no rule placed it)")):
        L += ["", f"## Examples: {name}", f(a["examples"][k])]
    return "\n".join(L) + "\n"


def run(root: Path, cfg: dict) -> str:
    from . import league_tags as LT
    news = LT.load_news(root)
    md = report_md(audit(news, cfg)) if len(news) else "no stored headlines\n"
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "league_report_tiers.md").write_text(md, encoding="utf-8")
    return md
