"""Real / reported / rumor tiers by keyword and outlet rules (ANCHOR-PREREG Amendment 10). Free, no model. Tiers are a sorting aid you can check by eye, not truth."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["tiers"]


def compile_rules(cfg: dict) -> dict:
    S = settings(cfg)
    c = lambda k: [re.compile(p, re.I) for p in S[k]]
    return {"confirm": c("confirm_patterns"), "rumor": c("rumor_patterns"), "reporting": c("reporting_patterns"), "datepaper": c("date_or_paper_words"), "scheduled": c("scheduled_patterns"), "unnamed": c("unnamed_source_patterns"), "notconf": c("not_confirmation_patterns"), "notrep": c("not_reporting_patterns"), "realev": c("real_event_patterns"), "hedge": c("hedge_patterns"), "notreal": c("not_real_event_patterns"),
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
    if any(p.search(h) for p in R["scheduled"]) and not any(p.search(h) for p in R["unnamed"]) and not any(p.search(h) for p in R["notreal"]):
        return "1", "scheduled event (date/paper beats soft wording)"
    if any(p.search(h) for p in R["realev"]) and not any(p.search(h) for p in R["unnamed"]) and not any(p.search(h) for p in R["rumor"]) and not any(p.search(h) for p in R["hedge"]) and not any(p.search(h) for p in R["notreal"]):
        return "1", "announced deal or reported results"
    conf = any(p.search(h) for p in R["confirm"]) and not any(p.search(h) for p in R["notconf"])
    rum = any(p.search(h) for p in R["rumor"])
    paper = any(p.search(h) for p in R["datepaper"])
    if conf and not (rum and not paper):
        return "1", "confirmation wording"
    if rum or sc == "social":
        if sc == "reputable" and paper and rum:
            return "2", "reputable outlet, unnamed-source wording but a date/paper word"
        return "3", "hype / rumor wording" if rum else "social / unvetted source"
    if sc == "reputable" and any(p.search(h) for p in R["reporting"]) and not any(p.search(h) for p in R["notrep"]):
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
    return knob_weight(tier, cfg)


def shadow_weight(tier: str, cfg: dict) -> float:
    """The weight the dial WOULD give (shadow mode shows it without changing any number)."""
    return knob_weight(tier, cfg)


def knob_weight(tier: str, cfg: dict, untiered: float | None = None) -> float:
    """Trust knob 0-10 per tier; dose weight = knob / 10 (tier 1 real, 2 reported, 3 rumor, 'untiered')."""
    T = settings(cfg)["trust"]
    name = {"1": "real", "2": "reported", "3": "rumor"}.get(tier, "untiered")
    v = untiered if (untiered is not None and name == "untiered") else T[name]
    return float(v) / 10.0


def knobs(cfg: dict) -> dict:
    S = settings(cfg)
    return {"real": S["trust"]["real"], "reported": S["trust"]["reported"], "rumor": S["trust"]["rumor"], "labels": S.get("labels", {}), "untiered": S["trust"]["untiered"], "scale": "0-10 (dose weight = knob / 10)",
            "tiers_apply": bool(S.get("apply")), "door_shrink": cfg["league"]["anchor"]["timeline"]["door_shrink"]}


def _norm(h, n: int) -> str:
    import re as _re
    return _re.sub(r"[^a-z0-9]", "", str(h).lower())[:n]


def dedup(news: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Collapse near-identical headlines (same ticker, same UTC day, same leading letters/digits): one syndicated story is one story."""
    n = int(settings(cfg)["dedup"]["key_chars"])
    day = pd.to_datetime(news["time"], utc=True).dt.strftime("%Y-%m-%d")
    key = news["headline"].map(lambda h: _norm(h, n))
    return news.loc[~pd.DataFrame({"t": news["ticker"].to_numpy(), "d": day.to_numpy(), "k": key.to_numpy()}).duplicated().to_numpy()].reset_index(drop=True)


def _auc(score: np.ndarray, hit: np.ndarray) -> float:
    s = pd.Series(score).rank()
    n1 = int(hit.sum()); n0 = len(hit) - n1
    if n1 == 0 or n0 == 0:
        return float("nan")
    return float((s[hit.astype(bool)].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def knob_test(root: Path, cfg: dict) -> dict:
    """Walk-forward test of the untiered knob (0 / 2.5 / 5 / 10) on stored 2026 headlines. Score = |net signed tag dose| on a ticker-day; target = a big market-adjusted day-0 move
    (|x| >= big_x). Pick the knob on days before train_end, report the same knob on the days after. Size only: direction is a coin flip and is not scored here."""
    from . import league_anchor as LA, league_tags as LT
    S = cfg["league"]["anchor"]; K = settings(cfg)["knob"]
    news = LT.load_news(root)
    if news.empty:
        return {"error": "no stored headlines"}
    n_raw = len(news)
    news = dedup(news, cfg)
    t = tier_news(news, cfg)
    rules = LT.compile_rules(cfg)
    bars = {x: b for x in set(t["ticker"]) | {"SPY"} if (b := LA._bars(root, x)) is not None}
    spy = bars.get("SPY")
    rows = []
    for r in t.itertuples():
        b = bars.get(r.ticker)
        if b is None:
            continue
        types = [k for k in LT.tag_headline(r.headline, rules) if rules[k][0] != 0]
        if not types:
            continue
        d0 = LT.effective_day(r.time, b.index, cfg)
        if d0 is None:
            continue
        for k in types:
            rows.append((r.ticker, d0, r.tier, rules[k][0]))
    d = pd.DataFrame(rows, columns=["ticker", "day0", "tier", "sign"])
    if d.empty:
        return {"error": "no tagged headlines"}
    cache: dict = {}

    def x0(tk, day):
        key = (tk, day)
        if key not in cache:
            b = bars[tk]
            ex = b["close"].pct_change() - spy["close"].pct_change().reindex(b.index)
            i = b.index.get_loc(day)
            base = ex.iloc[max(0, i - 250):i].abs().median() * 1.4826
            cache[key] = ex.iloc[i] / base if base and np.isfinite(base) else np.nan
        return cache[key]
    grp = d.groupby(["ticker", "day0"])
    days = grp.size().reset_index(name="n")[["ticker", "day0"]]
    days["x"] = [abs(x0(a, b)) for a, b in zip(days["ticker"], days["day0"])]
    days = days[days["x"].notna()].reset_index(drop=True)
    days["big"] = (days["x"] >= float(S["big_x"])).astype(int)
    tcount = {tt: d[d["tier"] == tt].groupby(["ticker", "day0"])["sign"].sum() for tt in ("1", "2", "3", "untiered")}   # signed sum per tier
    cut = pd.Timestamp(K["train_end"])
    out = []
    for kn in K["grid"]:
        sc = np.zeros(len(days))
        net = sum(tcount[tt].reindex(pd.MultiIndex.from_frame(days[["ticker", "day0"]])).fillna(0).to_numpy() * knob_weight(tt, cfg, untiered=kn) for tt in tcount)
        sc = np.abs(net)
        tr, te = (days["day0"] < cut).to_numpy(), (days["day0"] >= cut).to_numpy()
        out.append({"untiered_knob": kn, "train_auc": round(_auc(sc[tr], days["big"].to_numpy()[tr]), 4), "test_auc": round(_auc(sc[te], days["big"].to_numpy()[te]), 4)})
    tab = pd.DataFrame(out)
    tr_n, te_n = int((days["day0"] < cut).sum()), int((days["day0"] >= cut).sum())
    thin = tr_n < int(K["min_days"]) or te_n < int(K["min_days"])
    best = tab.sort_values(["train_auc", "untiered_knob"], ascending=[False, True]).iloc[0]
    return {"headlines_raw": n_raw, "headlines_after_dedup": len(news), "ticker_days": len(days), "train_days": tr_n, "test_days": te_n, "big_share": round(float(days["big"].mean()), 3),
            "table": tab, "chosen_on_train": float(best["untiered_knob"]), "test_auc_at_chosen": float(tab.loc[tab["untiered_knob"] == best["untiered_knob"], "test_auc"].iloc[0]), "thin": thin,
            "note": "AUC 0.5 = no skill. Pick on train days only; the test column is the honest number. Size only. Fixed tier knobs (real 10, reported 5, rumor 0) are held as set."}


def knob_md(k: dict) -> str:
    if k.get("error"):
        return f"# Untiered knob test\n\n{k['error']}\n"
    return "\n".join(["# Untiered trust knob, walk-forward on stored 2026 headlines ($0)", "",
                      f"Headlines {k['headlines_raw']} -> {k['headlines_after_dedup']} after dedup of near-identical stories. Ticker-days {k['ticker_days']} (train {k['train_days']}, test {k['test_days']}); big-move share {k['big_share']}.",
                      "", "```", k["table"].to_string(index=False), "```", "",
                      f"Chosen on train days: untiered knob {k['chosen_on_train']} (test AUC {k['test_auc_at_chosen']}). {'THIN: too few days either side, treat as a start only. ' if k['thin'] else ''}{k['note']}"]) + "\n"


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
    for k, name in (("1", "Tier 1 real / scheduled"), ("2", "Tier 2 reported"), ("3", "Tier 3 hype / rumor"), ("untiered", "Untiered (no rule placed it)")):
        L += ["", f"## Examples: {name}", f(a["examples"][k])]
    return "\n".join(L) + "\n"


def _tokens(h) -> frozenset:
    import re as _re
    stop = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "as", "is", "at", "by", "with", "from", "its", "it", "stock", "stocks", "shares"}
    return frozenset(w for w in _re.findall(r"[a-z0-9$%.]+", str(h).lower()) if w not in stop and len(w) > 1)


def source_study(root: Path, cfg: dict, min_jaccard: float = 0.6) -> dict:
    """One news platform + SEC paper, tier by type not outlet: what would change? (1) how many stored headlines are the same story under another outlet (near-duplicates: same ticker, same UTC day,
    word overlap >= min_jaccard); (2) how many tier decisions rest on the outlet name alone; (3) the tier table with outlet lists emptied vs as now."""
    import copy
    from . import league_tags as LT
    news = LT.load_news(root)
    if news.empty:
        return {"error": "no stored headlines"}
    n = len(news)
    day = pd.to_datetime(news["time"], utc=True).dt.strftime("%Y-%m-%d")
    news = news.assign(_d=day.to_numpy(), _tok=news["headline"].map(_tokens))
    dup = 0
    multi_outlet = 0
    for _, g in news.groupby(["ticker", "_d"]):
        toks, srcs = list(g["_tok"]), list(g["source"].fillna(""))
        seen: list[int] = []
        for i, a in enumerate(toks):
            hit = next((j for j in seen if srcs[j] != srcs[i] and len(a) >= 3 and len(toks[j]) >= 3 and len(a & toks[j]) / len(a | toks[j]) >= min_jaccard), None)
            if hit is not None:
                dup += 1
                multi_outlet += 1
            else:
                seen.append(i)
    t_now = tier_news(news.drop(columns=["_d", "_tok"]), cfg)
    c2 = copy.deepcopy(cfg)
    for k in ("primary_sources", "reputable_sources", "social_sources"):
        c2["league"]["anchor"]["tiers"][k] = []
    t_no = tier_news(news.drop(columns=["_d", "_tok"]), c2)
    mat = pd.crosstab(t_now["tier"].rename("with outlet lists"), t_no["tier"].rename("wording only"))
    changed = int((t_now["tier"].to_numpy() != t_no["tier"].to_numpy()).sum())
    outlet_why = t_now["why"].isin(["primary source", "social / unvetted source", "reputable outlet reporting"]).sum()
    return {"headlines": n, "near_duplicate_cross_outlet": dup, "near_duplicate_share": round(dup / n, 4), "tiers_changed_if_outlet_ignored": changed, "changed_share": round(changed / n, 4),
            "decided_by_outlet_name": int(outlet_why), "matrix": mat, "outlets": int(news["source"].nunique()), "top_outlet_share": round(float(news["source"].value_counts(normalize=True).iloc[0]), 3)}


def source_md(r: dict) -> str:
    if r.get("error"):
        return "# News source structure\n\n" + r["error"] + "\n"
    return "\n".join(["# One news platform + SEC paper: what would change? ($0, stored headlines)", "",
                      f"Headlines {r['headlines']} from {r['outlets']} outlets (largest outlet {r['top_outlet_share']:.0%}).",
                      f"Same story under another outlet (same ticker and day, word overlap >= 0.6): {r['near_duplicate_cross_outlet']} headlines ({r['near_duplicate_share']:.1%}).",
                      f"Tier decisions that rest on the outlet name: {r['decided_by_outlet_name']}; tier changes if outlet lists are ignored (wording only): {r['tiers_changed_if_outlet_ignored']} ({r['changed_share']:.1%}).", "",
                      "```", r["matrix"].to_string(), "```"]) + "\n"


def run_source(root: Path, cfg: dict) -> str:
    md = source_md(source_study(root, cfg))
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "league_report_sources.md").write_text(md, encoding="utf-8")
    return md


def run_knob(root: Path, cfg: dict) -> str:
    md = knob_md(knob_test(root, cfg))
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "league_report_knob.md").write_text(md, encoding="utf-8")
    return md


def run(root: Path, cfg: dict) -> str:
    from . import league_tags as LT
    news = LT.load_news(root)
    md = report_md(audit(news, cfg)) if len(news) else "no stored headlines\n"
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "league_report_tiers.md").write_text(md, encoding="utf-8")
    return md


def sample(root: Path, cfg: dict, ticker: str, headline: str, source: str, time_iso: str, url: str = "") -> dict:
    """Read-only audit: run ONE headline through every classification step with the stored rules and time each step. Writes nothing."""
    import json
    import time as _t
    from . import league_tags as LT
    out: dict = {"stages": []}

    def stage(name, fn):
        t0 = _t.perf_counter()
        v = fn()
        out["stages"].append({"step": name, "ms": round((_t.perf_counter() - t0) * 1000, 2), "result": v})
        return v
    rec = stage("receive (record exactly as stored)", lambda: {"ticker": ticker, "time": time_iso, "headline": headline, "source": source, "url": url})
    ts = pd.Timestamp(time_iso)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")

    def dup():
        p = root / "store" / "talk" / "finnhub_news" / f"{ticker}.parquet"
        if not p.exists():
            return "no stored file for this ticker, cannot check"
        old = pd.read_parquet(p)
        d = pd.to_datetime(old["time"], utc=True).dt.strftime("%Y-%m-%d") == ts.strftime("%Y-%m-%d")
        n = int(settings(cfg)["dedup"]["key_chars"])
        hit = old[d & (old["headline"].map(lambda h: _norm(h, n)) == _norm(headline, n))]
        return f"duplicate of {len(hit)} stored headline(s) the same day" if len(hit) else "new story"
    stage("dedup (same ticker, same day, same opening text)", dup)
    R = compile_rules(cfg)
    tier, why = stage("tier sort", lambda: tier_of(headline, source, url, R))
    w = knob_weight(tier, cfg) if settings(cfg).get("apply") else 1.0
    rules = LT.compile_rules(cfg)
    types = stage("keyword type tag", lambda: {k: rules[k][0] for k in LT.tag_headline(headline, rules)})
    signs = {v for v in types.values() if v != 0}
    state = "wait" if (not types or (types and not signs and True)) and not signs else ("mixed" if len(signs) > 1 else ("good" if signs == {1} else "bad"))
    state = stage("good / bad / mixed / wait stamp", lambda: state if types else "untagged (no type matched)")
    timing = stage("timing vs the bell", lambda: LT.timing_of(ts, cfg))
    dose = round(float(cfg["league"]["anchor"]["news_tag_dose"]) * w, 3)
    signed = {k: dose * v for k, v in types.items() if v != 0}
    stage("dose to the stock (base dose x trust knob / 10)", lambda: {"tier": tier, "trust_weight": w, "dose_size": dose, "signed_by_type": signed, "note": "hype/rumor = flag only, no dose" if w == 0 else ""})
    sp = root / "reports" / "league_structure.json"

    def linked():
        if not sp.exists():
            return "no saved structure file (run --task morning first)"
        d = json.loads(sp.read_text(encoding="utf-8"))
        pr = [p for p in d.get("pillars", []) if p.get("ticker") == ticker]
        return pr[0] if pr else f"{ticker} is not a named pillar, so no propagation to linked names"
    stage("dose to pillar-linked names (saved pillar weights)", linked)

    def hist():
        if not sp.exists():
            return "no saved structure file"
        th = json.loads(sp.read_text(encoding="utf-8")).get("timeline", {}).get("type_history", {})
        return {k: th.get(k) for k in types} or "no type, no history"
    stage("both-doors / averages from headline-type history", hist)
    out["total_ms"] = round(sum(s["ms"] for s in out["stages"]), 2)
    out["record"] = rec
    return out


def sample_md(s: dict) -> str:
    L = [f"# One headline through every step (read-only, $0). Total {s['total_ms']} ms", ""]
    for st in s["stages"]:
        L.append(f"- **{st['step']}** ({st['ms']} ms): {st['result']}")
    return "\n".join(L) + "\n"
