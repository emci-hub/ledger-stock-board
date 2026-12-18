"""Driver Lab, Part 7 step 1 ("What's driving it"). Descriptive only: no pass/fail, no trading rule, no model, not a trial.

    python crowd-data/driver_lab.py text [--tickers NVDA ...] [--limit 5]   score 8-K text (dial driver_lab.filing_text.enabled;
                                                                         needs SEC_USER_AGENT; stores hits only)
    python crowd-data/driver_lab.py tables                               empty desk tables (dial driver_lab.event_tables.enabled)
    python crowd-data/driver_lab.py relations                            10-K who-mentions-whom map (dial driver_lab.relations.enabled)
    python crowd-data/driver_lab.py policy                               Federal Register policy events (dial driver_lab.policy.enabled)
    python crowd-data/driver_lab.py news-fetch                           Alpha Vantage headlines (dial driver_lab.news_ai.enabled)
    python crowd-data/driver_lab.py news-tag [--limit 20]                one Claude model tags each headline (same dial)
    python crowd-data/driver_lab.py news-check                           hand-check sample / agreement (reports/news_check.csv)
    python crowd-data/driver_lab.py dip-test --list                      E2 test universe (PREREGISTRATION E2) + fetch commands
    python crowd-data/driver_lab.py dip-test [--open-holdout]            run E2 ONCE (dial driver_lab.dip_test.enabled)
    python crowd-data/driver_lab.py tag [--refreeze]                     driver tags per ticker-day + report
                                                                         (dial driver_lab.classifier.enabled)

Writes <data_root>/store/driver_lab/tags/<TICKER>.parquet and <data_root>/reports/driver_tags.md.
"""
import argparse
import copy
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from crowd_data import filing_ai as FA  # noqa: E402
from crowd_data import drivers as DR, event_decay as ED, event_tables as ET, filing_text as FT, reader_feed as RF, daily as DY  # noqa: E402
from crowd_data import dip_test as DT, news_ai as NA, policy as PO, relations as RL  # noqa: E402
from crowd_data import mini_regime as MR  # noqa: E402
from crowd_data.clean_options import read_options  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.regimes import earnings_from_8k, load_macro, settings as reg_settings, tag  # noqa: E402
from crowd_data.sources import sec_filings  # noqa: E402
from crowd_data.sources.sec_filings import read_filings  # noqa: E402


def calgary(ts=None) -> str:
    from zoneinfo import ZoneInfo
    return (ts or datetime.now(ZoneInfo("UTC"))).astimezone(ZoneInfo("America/Edmonton")).strftime("%Y-%m-%d %H:%M %Z")


def md_table(rows: list[dict], cols: list[str]) -> str:
    def f(v):
        return "n/a" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
    return "\n".join(["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
                     + ["| " + " | ".join(f(r.get(c)) for c in cols) + " |" for r in rows])


def need(cfg: dict, path: str):
    node = cfg
    for k in path.split("."):
        node = (node or {}).get(k)
    if not node:
        sys.exit(f"Dial {path} is off: set it true in crowd-data/config.local.yaml.")


def cmd_text(cfg, a):
    need(cfg, "driver_lab.filing_text.enabled")
    root = data_root(cfg)
    names = a.tickers or DR.settings(cfg)["tickers"]
    gj, gt = sec_filings.http_pair(cfg)
    t0 = time.monotonic()
    out = FT.run(cfg, root, gj, gt, names, a.limit, cache_only=a.rescore)
    secs = time.monotonic() - t0
    new = sum(v.get("new", 0) for v in out["results"].values())
    left = sum(len(FT.wanted(read_filings(root, t), cfg)) for t in names) - sum(
        v.get("total", 0) for v in out["results"].values())
    print(f"done in {secs:.0f}s: {new} filings scored" + (f" ({secs / new:.1f}s each); about {left} left, "
                                                          f"~{left * secs / new / 60:.0f} min" if new else ""))


def cmd_text_check(cfg, a):
    """Hand-check sheet: random -3 / -2 filings with the text around the hit (cached text only; no prices)."""
    need(cfg, "driver_lab.filing_text.enabled")
    root = data_root(cfg)
    names = a.tickers or DR.settings(cfg)["tickers"]
    rows = FT.examples(cfg, root, names, per_bucket=a.n, buckets=tuple(a.buckets))
    rep = Path(__file__).resolve().parent / "reports"
    rep.mkdir(exist_ok=True)
    lines = [f"# 8-K label hand check (rules {FT.rules_id(cfg)}, {calgary()} Calgary)", "",
             "Text only: no prices or returns were loaded. Mark each row OK (really bad news) or NO.", "",
             "| # | sev | ticker | filed | items | hit | text around the hit | OK? |", "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        ev = (r["evidence"] or "(text not cached)").replace("|", "/")
        lines.append(f"| {i} | {r['bucket']} | {r['ticker']} | {r['filed']} | {r['items']} | {r['hits']} | {ev} | |")
    (rep / "text_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {rep / 'text_check.md'} ({len(rows)} rows)")


def _gold(cfg, override=None):
    path = Path(override) if override else Path(__file__).resolve().parent.parent / FA.settings(cfg)["gold_file"]
    return pd.read_csv(path, dtype={"items": str}) if path.exists() else None


def _model(cfg, a):
    if getattr(a, "model", None):
        cfg = copy.deepcopy(cfg)
        cfg["driver_lab"]["filing_ai"]["model"] = a.model
    return cfg


def cmd_filing_ai(cfg, a):
    """AI bad-news labels for cached 8-Ks (no SEC calls). --gold = only the hand-checked filings (the exam)."""
    need(cfg, "driver_lab.filing_ai.enabled")
    cfg = _model(cfg, a)
    root = data_root(cfg)
    names = a.tickers or DR.settings(cfg)["tickers"]
    call = FA.make_call(cfg)
    g = _gold(cfg, a.gold_file) if (a.gold or a.gold_file) else None
    if g is not None:
        names = sorted(set(g["ticker"]))
    plan = FA.plan_run(cfg, root, names, gold=g, start=a.start, end=a.end, limit=a.limit)
    ok, lines = FA.gate_check(plan, a.reason, a.confirm)
    print("\n".join(lines))
    if not ok:
        sys.exit(0 if "DRY RUN" in lines[-1] else 2)
    t0 = time.monotonic()
    critic = FA.make_critic_call(cfg) if FA.critic_on(cfg) else None
    out = FA.label(cfg, root, call, names, a.limit, gold=g, start=a.start, end=a.end, critic=critic,
                   budget_usd=float(plan["cap_usd"]))
    spent = sum(v.get("spent_usd", 0) for v in out.values())
    FA.record_run(cfg, root, a.reason, plan, spent)
    print(f"API credit spent this run (list price): ${spent:.2f} of cap ${plan['cap_usd']}")
    n = sum(v["labelled"] for v in out.values())
    chars = sum(v["chars"] for v in out.values())
    tin = sum(v.get("in_tokens", 0) for v in out.values())
    tout = sum(v.get("out_tokens", 0) for v in out.values())
    c = FA.cost_per_1000(cfg, tin, tout, n)
    usd = f"${c['usd_per_1000']} per 1,000 filings" if c["usd_per_1000"] is not None else "price unknown (config)"
    print(f"done in {time.monotonic() - t0:.0f}s: {n} filings labelled ({chars} chars sent); measured "
          f"{tin} input + {tout} output tokens = {usd} at {FA.settings(cfg)['model']} list price (no batch discount)")


def cmd_filing_ai_check(cfg, a):
    cfg = _model(cfg, a)
    root = data_root(cfg)
    g = _gold(cfg, a.gold_file)
    if g is None:
        sys.exit("no gold file")
    g = FA.gold_with_grades(cfg, g)                 # exam 8 sheets: hand grade 0-10 -> real_bad
    g = g.dropna(subset=["real_bad"]).astype({"real_bad": int})
    labs = [FA.read_labels(root, t) for t in sorted(set(g["ticker"]))]
    labs = [x for x in labs if x is not None and len(x)]
    if not labs:
        sys.exit("no AI labels yet (run filing-ai --gold)")
    lab = pd.concat(labs, ignore_index=True)
    lab = lab[lab["prompt_id"] == FA.prompt_id(cfg)]
    r = FA.gold_agreement(lab, g)
    G = FA.settings(cfg).get("gate") or {}
    gt = FA.gate(cfg, r, g)
    rep = Path(__file__).resolve().parent / "reports"
    rep.mkdir(exist_ok=True)
    pct = lambda v: "n/a" if v != v else f"{v:.0%}"                                          # noqa: E731
    bur = (f" Buried bad news (charges / write-downs inside good reports): caught {gt['buried_caught']} of "
           f"{gt['buried_n']}." if gt["buried_n"] is not None else " Buried bad news: no `buried` column filled.")
    lines = [f"# AI 8-K labels vs hand check (prompt {FA.prompt_id(cfg)}, {calgary()} Calgary)", "",
             f"model {FA.settings(cfg)['model']}; matched {r['n']} of {len(g)} gold rows, {gt['n_bad']} real bad "
             f"(need {G.get('min_real_bad', 20)}). precision {pct(r['precision'])} (need {G.get('min_precision', 0.75):.0%}), "
             f"recall {pct(r['recall'])} (need {G.get('min_recall', 0.8):.0%}); agreement {pct(r['agreement'])} "
             f"(reported only).{bur} {'PASS' if gt['pass'] else 'NOT YET'}", "",
             "| ticker | filed | items | hand | AI tone | new? | category | quote |", "|---|---|---|---|---|---|---|---|"]
    lines[3:3] = FA.exam_extras(lab, g, r, cfg) + [""]
    if "anchor" in g and FA.cascade_on(cfg) and "cascade_tier" in lab:      # EXAM10 anchor calibration
        al, ar = FA.anchor_report(cfg, lab, g)
        lines[3:3] = al + [""]
        print(f"anchors CONFIRMED {ar['anchor_confirmed']:.0%} of {ar['anchors']}, blind false CONFIRMED "
              f"{ar['blind_false_confirmed']:.1%}, junk in WATCH {ar['watch_junk_share']:.0%} -> "
              f"{'PASS' if ar['pass'] else 'NOT YET'}")
        g = g[pd.to_numeric(g["anchor"], errors="coerce").fillna(0).astype(int) == 0]
    if FA.cascade_on(cfg) and "cascade_tier" in lab and lab["cascade_tier"].notna().any():
        cl, cr = FA.cascade_report(cfg, lab, g)
        lines[3:3] = cl + [""]
        if cr:
            print(f"arm B: CONFIRMED precision {cr['confirmed_precision']:.0%}, CONFIRMED+WATCH recall "
                  f"{cr['cw_recall']:.0%}, WATCH {cr['watch_share']:.0%} of flags -> {'PASS' if cr['pass'] else 'NOT YET'}")
    for x in r["rows"].itertuples(index=False):
        lines.append(f"| {x.ticker} | {x.filed} | {x.items} | {'bad' if x.real_bad else 'no'} | {x.tone} | "
                     f"{x.new_info} | {x.category} | {str(x.quote).replace('|', '/')[:160]} |")
    (rep / (Path(a.gold_file).stem + "_check.md" if a.gold_file else "filing_ai_check.md")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[2])
    print("wrote the check table under reports/")


def cmd_spill_days(cfg, a):
    """Descriptive: how each neighbour moved on chosen event days of one company (no setup, no grading)."""
    from crowd_data import spill_days as SD
    root = data_root(cfg)
    df = SD.table(root, a.source, a.days, a.tickers, bench=a.bench)
    rep = Path(__file__).resolve().parent / "reports"
    rep.mkdir(exist_ok=True)
    lines = [f"# Spillover days for {a.source} ({calgary()} Calgary)", "",
             "Close-to-close return minus SPY; x normal = vs that name's average absolute excess move over the 60 "
             "trading days before. corr = correlation with the source over the 120 days before. Descriptive only.", ""]
    for d, g in df.groupby("day", sort=False):
        lines += [f"## {d}", "", "| ticker | return % | vs SPY % | x normal | corr before | 10-K link | note |",
                  "|---|---|---|---|---|---|---|"]
        g = g.assign(_o=g["ticker"].ne(a.source)).sort_values(["_o", "excess_pct"])
        for x in g.itertuples(index=False):
            f = lambda v, n=1: "" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{n}f}"  # noqa: E731
            lines.append(f"| {x.ticker} | {f(getattr(x, 'ret_pct', None))} | {f(getattr(x, 'excess_pct', None))} | "
                         f"{f(getattr(x, 'x_normal', None))} | {f(getattr(x, 'corr_before', None), 2)} | "
                         f"{getattr(x, 'link', None) or ''} | {x.note or ''} |")
        lines.append("")
    out = rep / f"spill_days_{a.source}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {out}")


def cmd_filing_ai_sheet(cfg, a):
    """Blind fresh exam: random cached 8-Ks outside the gold set -> reports/fresh_gold.csv (fill real_bad 1/0) and a
    readable reports/fresh_gold.md. Shows the filing's own item text only, never the AI's label."""
    root = data_root(cfg)
    from crowd_data import corpus as CO
    names = a.tickers or (CO.ai_race_tickers(cfg) if a.ai_race else None) or DR.settings(cfg)["tickers"]
    rep = Path(__file__).resolve().parent / "reports"
    rep.mkdir(exist_ok=True)
    excl = set()
    for f in a.exclude or []:                       # earlier exams: their filing days are spent
        e = pd.read_csv(f)
        excl |= set(zip(e["ticker"], pd.to_datetime(e["filed"]).dt.date.astype(str)))
    if (cfg["driver_lab"].get("corpus") or {}).get("enabled"):   # burned registry: every day any sheet ever drew
        from crowd_data import corpus as CO
        b = CO.burned(root, rep)
        excl |= set(zip(b["ticker"], b["filed"]))
    hold = None
    if (cfg["driver_lab"].get("ai_race") or {}).get("enabled"):
        from crowd_data import corpus as CO
        hold = (lambda t, d: CO.is_holdout(t, d, cfg) != bool(a.holdout))   # True = skip this day
    if a.holdout:
        print("HOLDOUT DRAW: the locked AI-race holdout, for the final pre-paper test only")
    df = FA.fresh_sample(cfg, root, names, _gold(cfg), n=a.n, seed=a.seed, neg_share=a.neg_share,
                         shock_share=a.shock_share, shock_min_x=a.shock_min_x, exclude=excl, skip_day=hold)
    out = rep / f"{a.out}.csv"
    if out.exists():
        raise SystemExit(f"{out.name} exists: pick a new --out (an exam sheet is never overwritten)")
    df.drop(columns=["excerpt"]).to_csv(out, index=False)
    head = (f"# Fresh blind exam: is this NEW, real bad news for the company? (fill real_bad 1/0 in {out.name}; "
            "buried = 1 when the bad news is a charge, write-down or weak guide inside an otherwise-good report)")
    if FA.cascade_on(cfg):                          # exam 8: grade 0-10 on the frozen anchors; real_bad = grade >= 7
        A = FA.settings(cfg)["critic"]["cascade"]["anchors"]
        head = (f"# Exam 8 blind sheet: grade each filing day 0-10 (column `grade` in {out.name}; leave real_bad blank, "
                f"it follows from the grade). buried = 1 when the bad news sits inside an otherwise-good report.\n\n"
                + "\n".join(f"- **{k}**: {v}" for k, v in A.items()))
    if FA.layers_on(cfg):                           # layer-aware: same scale, like-for-like anchors per layer
        head += "\n\nLayer anchors (same 0-10 scale; grade against the company's own layer):\n\n" + "\n".join(
            f"- **{n.replace('_', ' ')}** ({', '.join(L['tickers']) or 'none listed'}): {L['taxonomy']}. Anchors: "
            + "; ".join(f"{k} = {v}" for k, v in L["anchors"].items()) for n, L in FA.settings(cfg)["layers"]["map"].items())
    lines = [head, ""]
    for i, r in enumerate(df.itertuples(index=False), 1):
        lay = f", layer {FA.layer_of(cfg, r.ticker)}" if FA.layers_on(cfg) and FA.layer_of(cfg, r.ticker) else ""
        lines += [f"## {i}. {r.ticker} {r.filed} (items {r.items}{lay})", f"{r.url}", "", f"> {r.excerpt}", ""]
    (rep / f"{a.out}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote reports/{a.out}.csv + {a.out}.md ({len(df)} filings, {len(excl)} earlier exam days skipped)")


def cmd_filing_ai_requote(cfg, a):
    """POST-HOC: re-check stored critic quotes with the `ordered` matcher and score the exam again from the stored
    answers (no API calls, nothing written to the label store) -> reports/<sheet>_requote_POSTHOC.md."""
    root = data_root(cfg)
    g = FA.gold_with_grades(cfg, _gold(cfg, a.gold_file))
    g = g.dropna(subset=["real_bad"]).astype({"real_bad": int})
    labs = [FA.read_labels(root, t) for t in sorted(set(g["ticker"]))]
    lab = pd.concat([x for x in labs if x is not None and len(x)], ignore_index=True)
    lab = lab[lab["prompt_id"] == (a.prompt_id or FA.prompt_id(cfg))]
    if not len(lab):
        sys.exit("no labels for that prompt id")
    new = FA.requote(cfg, root, lab, mode=a.mode)
    changed = int((new["evidence_ok"].eq(True) & lab["evidence_ok"].eq(False)).sum())   # newly passing only (NaN != NaN bug)
    rep = Path(__file__).resolve().parent / "reports"
    before, rb = FA.cascade_report(cfg, lab, g)
    after, ra = FA.cascade_report(cfg, new, g)
    lines = [f"# POST-HOC quote re-check ({calgary()} Calgary): NOT A PASS/FAIL", "",
             f"Exam already seen. Stored critic answers re-checked with quote_match = {a.mode}; {changed} quote(s) now "
             "match. No API call, label store untouched. A fresh exam is the only test.", "", "## Before", ""] + before + [
             "", "## After (post-hoc)", ""] + after
    (rep / (Path(a.gold_file).stem + "_requote_POSTHOC.md")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{changed} quotes now match; CONFIRMED precision {rb.get('confirmed_precision', float('nan')):.0%} -> "
          f"{ra.get('confirmed_precision', float('nan')):.0%}, C+W recall {rb.get('cw_recall', float('nan')):.0%} -> "
          f"{ra.get('cw_recall', float('nan')):.0%}, watch share {rb.get('watch_share', float('nan')):.0%} -> "
          f"{ra.get('watch_share', float('nan')):.0%}, junk in WATCH {rb.get('watch_junk_share', float('nan')):.0%} -> "
          f"{ra.get('watch_junk_share', float('nan')):.0%} (POST-HOC)")


def cmd_corpus_check(cfg, a):
    """Corpus manifest + clean-up of corrupt / empty pulls and exact duplicate rows only (report only without --fix)."""
    from crowd_data import corpus as CO
    need(cfg, "driver_lab.corpus.enabled")
    CO.check(cfg, data_root(cfg), fix=a.fix)


def cmd_corpus_labels(cfg, a):
    """Import exam sheets into the versioned hand-label store and write reports/corpus_labels.md (tiers; never removes)."""
    from crowd_data import corpus as CO
    need(cfg, "driver_lab.corpus.enabled")
    root = data_root(cfg)
    rep = Path(__file__).resolve().parent / "reports"
    files = [Path(f) for f in (a.files or sorted(rep.glob("*_gold.csv")))]
    hand = CO.import_hand(cfg, root, files, labeller=a.labeller)
    labs = [FA.read_labels(root, t) for t in sorted(set(hand["ticker"]))]
    labs = [x for x in labs if x is not None and len(x)]
    ai = pd.concat(labs, ignore_index=True) if labs else None
    if ai is not None:
        ai = ai[ai["prompt_id"].isin(a.prompts or [FA.prompt_id(cfg)])]
    k = float((FA.settings(cfg)["critic"].get("cascade") or {}).get("gold_bad_min_grade", 7))
    t = CO.tiers(cfg, hand, ai, k)
    lines = [f"# Hand-label corpus ({calgary()} Calgary)", "",
             f"{len(hand)} label rows (all versions) from {hand['sheet'].nunique()} sheets; {len(t)} filing days. "
             f"AI compared: prompt(s) {', '.join(a.prompts or [FA.prompt_id(cfg)])}. Nothing is ever removed here.", "",
             "| tier | days |", "|---|---|"] + [f"| {k_} | {v} |" for k_, v in t["tier"].value_counts().items()] + [
             "", "Contested days (humans split, or a human and the AI disagree):", "",
             "| ticker | filed | votes | bad votes | grades | AI disagree | labellers | sheets |", "|---|---|---|---|---|---|---|---|"]
    for x in t[t["tier"] == "contested"].itertuples(index=False):
        lines.append(f"| {x.ticker} | {x.filed} | {x.votes} | {int(x.bad_votes)} | {x.grade_min}-{x.grade_max} | "
                     f"{x.ai_disagree} | {x.labellers} | {x.sheets} |")
    (rep / "corpus_labels.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"hand labels: {len(hand)} rows, {len(t)} days; tiers {t['tier'].value_counts().to_dict()}; wrote reports/corpus_labels.md")


def cmd_pilot(cfg, a):
    """Calendar pilot (descriptive only): events, day calendar, draft chains, fade, failures -> reports/pilot_calendar.md.
    No return sign, no P&L, no odds. Nothing here changes a rule."""
    from crowd_data import pilot as PL
    need(cfg, "driver_lab.pilot.enabled")
    P = PL.settings(cfg)
    root = data_root(cfg)
    store = root / "store"
    macro = load_macro(cfg)
    bench = _rets(store, DR.settings(cfg)["benchmark"])
    F = ED.freeze_settings(cfg)
    windows = ED.load_frozen(store / F["file"]) or {}
    band = tuple(P["band_x"])
    pid = FA.prompt_id(cfg)
    runs = [(t, P["start"], P["end"]) for t in P["tickers"]] + [(x["ticker"], x["start"], x["end"]) for x in P.get("extra") or []]
    lines = [f"# Calendar pilot ({calgary()} Calgary): DESCRIPTIVE ONLY", "",
             f"Pilot window {P['start']}..{P['end']} on {', '.join(P['tickers'])}"
             + "".join(f"; plus {x['ticker']} {x['start']}..{x['end']}" for x in P.get("extra") or []) + ". "
             "This window is SPENT for testing (PREREGISTRATION). No returns, no odds: sizes are |move vs SPY| in "
             "x-normal units only.", "",
             f"Decay windows: {'frozen file (' + F['file'] + ')' if windows else 'NOT FROZEN: config fallback only'}. "
             f"Transition band (DRAFT, not frozen): quiet days at {band[0]}-{band[1]}x normal. Reader prompt {pid}.", "",
             "Calendar key: `S` 2+ events cover the day (stack), `E` one event, `!` quiet day above the band "
             "(missed event?), `b` quiet day inside the band, `.` clean quiet.", ""]
    counts, fails, kept, L = [], [], {}, {}
    for t in dict.fromkeys(r[0] for r in runs):          # load once per name (pilot names + extra windows)
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            fails.append(f"{t}: no stock prices in the store")
            continue
        ep = store / "earnings" / f"{t}.parquet"
        fil = read_filings(root, t)
        earn = earnings_from_8k(fil, pd.read_parquet(ep) if ep.exists() else None, cfg)
        day = MR.daily_frame(pd.read_parquet(sp), cfg)
        day["abn"] = day["ret"] - day["date"].map(bench) if bench is not None else np.nan
        L[t] = {"day": day, "earn": earn, "fil": fil, "ev": ED.events(day["date"], earn, macro, fil, cfg)}
    spill_note = "Spillover: dial off (pillar events do not tag neighbours)."
    if (DR.settings(cfg).get("spillover") or {}).get("enabled") and L:
        rets = {t: x["day"].set_index("date")["ret"] for t, x in L.items()}
        pairs = DR.spillover({t: x["ev"] for t, x in L.items()}, rets, cfg)
        for t, x in L.items():
            se = DR.spill_events(pairs, t, x["day"]["date"])
            if len(se):
                x["ev"] = pd.concat([x["ev"], se], ignore_index=True).sort_values("i").reset_index(drop=True)
        spill_note = (f"Spillover: on, pillars {DR.settings(cfg)['spillover']['pillars']} (related = corr >= "
                      f"{DR.settings(cfg)['spillover']['min_corr']} over the days before Day 0, pilot names only).")
    lines.insert(4, spill_note + " ")
    for t, start, end in runs:
        if t not in L:
            continue
        day, earn, fil, ev = L[t]["day"], L[t]["earn"], L[t]["fil"], L[t]["ev"]
        tags, base = DR.classify(day[["date", "abn"]], ev, windows, cfg)
        tags["i"] = np.arange(len(tags))
        tags["abn"] = tags["date"].map(day.set_index("date")["abn"])
        codes = PL.day_codes(tags, band)
        if t in P["tickers"] and start == P["start"]:
            kept[t] = (tags, codes, ev)
        lab = FA.read_labels(root, t)
        lab = lab[lab["prompt_id"] == pid] if lab is not None and len(lab) else None
        lo, hi = pd.Timestamp(start), pd.Timestamp(end)
        cw = codes[(codes["date"] >= lo) & (codes["date"] <= hi)]
        ew = ev[(ev["date"] >= lo) & (ev["date"] <= hi)].copy()
        if lab is not None and len(lab):                 # by accession (two filings on one day keep their own label)
            by_acc = {str(a).replace("-", ""): f"{c}/{tn}" for a, c, tn in lab[["accession", "category", "tone"]].itertuples(index=False)}
            ev_acc = ew["evidence"].astype(str).str.replace("-", "", regex=False) if "evidence" in ew else pd.Series("", index=ew.index)
            ew["reader"] = [next((v for k, v in by_acc.items() if k and k in e), None) for e in ev_acc]
        gaps = [] if earn is not None and len(earn) else [f"{t}: no earnings dates"]
        if fil is None or not len(fil):
            gaps.append(f"{t}: no SEC filings")
        ch = PL.chains(ew, cw, int(P["chain_gap_days"]))
        if "reader" in ew:
            ch = ch.merge(ew[["i", "type", "reader"]], on=["i", "type"], how="left")
        fd_ = PL.fade(ew[ew["i"] + 5 < len(tags)], tags["move_x"])
        vc = cw["code"].value_counts()
        counts.append({"ticker": t, "window": f"{start}..{end}", "days": len(cw), "event": int(vc.get("E", 0)),
                       "stacked": int(vc.get("S", 0)), "band": int(vc.get("b", 0)), "unexplained": int(vc.get("!", 0)),
                       "clean quiet": int(vc.get(".", 0)), "events": len(ew),
                       "reader labels": 0 if lab is None else int(((pd.to_datetime(lab["filed"]) >= lo)
                                                                    & (pd.to_datetime(lab["filed"]) <= hi)).sum())})
        lines += [f"## {t} {start}..{end}", "", "```", *PL.month_grid(cw), "```", "",
                  "Events by class: " + ", ".join(f"{k} {v}" for k, v in ew["type"].value_counts().items()), ""]
        if len(ch):
            st = ch.dropna(subset=["story"])
            lines += [f"Draft chains: {st['story'].nunique()} stories, "
                      f"{int((st.groupby('story').size() > 1).sum())} with 2+ links.", "",
                      md_table([{k: (str(v.date()) if isinstance(v, pd.Timestamp) else v) for k, v in r.items() if k != "i"}
                                for r in st.head(int(P["max_chain_rows"])).to_dict("records")],
                               [c for c in st.columns if c != "i"]), ""]
        if len(fd_):
            lines += ["Fade of |move| (x normal) after each class, days 0-5:", "",
                      md_table(fd_.to_dict("records"), list(fd_.columns)), ""]
        fails += [f"{t}: {x}" for x in PL.failures(cw, ew, lab, gaps)]
    lines[8:8] = ["## Counts", "", md_table(counts, list(counts[0].keys())) if counts else "none", ""]
    # AI-race regime difference (emci 2026-12-10): same names, pilot window vs pre-race window(s), each normalised by
    # its OWN quiet baseline; plus the raw day-0 % so modern magnitude shows. Descriptive; decides pool vs covariate.
    wins = [(P.get("window_name") or "pilot", P["start"], P["end"])] + [
        (w["name"], w["start"], w["end"]) for w in P.get("compare_windows") or []]
    ev_rows, summs, caps = [], [], []
    for w, ws, we in wins:
        lo, hi = pd.Timestamp(ws), pd.Timestamp(we)
        abn_by, base_by = {}, {}
        for t, (tags, codes, ev) in kept.items():
            r, sm = PL.event_rows(t, w, tags, codes, ev, lo, hi)
            ev_rows.append(r)
            summs.append(sm)
            abn_by[t] = tags.set_index("date")["abn"]
            base_by[t] = sm["quiet_base_pct"]
        for t, (_, _, ev) in kept.items():
            caps.append(PL.capture_rows(t, w, ev, abn_by, base_by, lo, hi))
    if summs:
        allr = pd.concat([x for x in ev_rows if len(x)], ignore_index=True) if any(len(x) for x in ev_rows) else pd.DataFrame()
        cap = pd.concat([x for x in caps if len(x)], ignore_index=True) if any(len(x) for x in caps) else pd.DataFrame()
        lines += ["## AI-race regime difference (descriptive; the prices judge, nothing tuned)", "",
                  "Windows: " + "; ".join(f"{w} {a}..{b}" for w, a, b in wins) + ". Each window is measured against its "
                  "own clean-quiet baseline (x columns); d0_pct_median is the raw day-0 |move vs SPY| in %.", "",
                  "Quiet days per name and window:", "", md_table(summs, list(summs[0].keys())), ""]
        if len(allr):
            rt = PL.regime_table(allr, min_n=int(P.get("min_n", 5)))
            lines += ["Per event class (stacked vs single = day-0 size when 2+ events cover the day):", "",
                      md_table(rt.to_dict("records"), list(rt.columns)), ""]
        if len(cap):
            ct = cap.groupby(["type", "window"])["capture_x"].agg(["count", "mean", "median"]).round(2).reset_index()
            lines += ["Neighbour capture (other pilot names' |move| on a name's company-event day, x their own quiet "
                      "baseline; size only, sign needs link types):", "",
                      md_table(ct.to_dict("records"), list(ct.columns)), ""]
    lines += ["## Tagging failures (every one visible)", ""] + [f"- {x}" for x in fails] + [""]
    lines += ["## Hypotheses noticed (for pre-registration only; nothing was tuned)", "",
              "- (filled in by hand after reading; empty means none)", ""]
    rep = root / "reports"                                  # beside driver_tags.md (data folder, never git)
    rep.mkdir(exist_ok=True)
    (rep / "pilot_calendar.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {rep / 'pilot_calendar.md'} ({len(runs)} runs, {len(fails)} failure lines)")


def cmd_tables(cfg, a):
    need(cfg, "driver_lab.event_tables.enabled")
    for line in ET.write_empty(data_root(cfg)):
        print(line)


def cmd_reader_feed(cfg, a):
    need(cfg, "driver_lab.reader_feed.enabled")
    df = RF.build(cfg, data_root(cfg))
    p = RF.write(cfg, data_root(cfg))
    print(f"{len(df)} rows -> {p}")
    print(df.groupby("tier").size().to_string() if len(df) else "no CONFIRMED / WATCH rows yet")


def cmd_daily_list(cfg, a):
    need(cfg, "driver_lab.daily.enabled")
    df = DY.new_filings(cfg, data_root(cfg), a.tickers or DR.settings(cfg)["tickers"])
    print(f"{len(df)} new 8-Ks not yet labelled (free, no AI):")
    print(df.to_string(index=False) if len(df) else "none")


def cmd_daily_ai(cfg, a):
    need(cfg, "driver_lab.daily.enabled")
    need(cfg, "driver_lab.filing_ai.enabled")
    names = a.tickers or DR.settings(cfg)["tickers"]
    ok, lines = DY.gate(cfg, data_root(cfg), names, a.reason, a.confirm)
    print("\n".join(lines))
    if not ok:
        refused = [l for l in lines if l.startswith("REFUSED")]
        quiet = ("nothing to read", "already ran today")      # a quiet day or a rerun is not an error (no alert)
        sys.exit(0 if "DRY RUN" in lines[-1] or all(any(q in l for q in quiet) for l in refused) else 2)
    cfg = DY.ai_cfg(cfg)
    start = DY._start(cfg, datetime.now().date().isoformat())
    plan = FA.plan_run(cfg, data_root(cfg), names, start=start)
    critic = FA.make_critic_call(cfg) if FA.critic_on(cfg) else None
    try:
        with DY.run_lock(data_root(cfg)):
            out = FA.label(cfg, data_root(cfg), FA.make_call(cfg), names, None, start=start,
                           critic=critic, budget_usd=float(plan["cap_usd"]))
    except DY.Busy as e:
        print(f"SKIPPED: {e}; the next daily run catches up (lookback covers it).")
        return
    spent = sum(v.get("spent_usd", 0) for v in out.values())
    FA.record_run(cfg, data_root(cfg), a.reason, plan, spent)
    print(f"API credit spent (list price): ${spent:.2f} of daily cap ${plan['cap_usd']}")


def cmd_inventory(cfg, a):
    """Free, read-only: what is cached, what is labelled (by version / tier / category), and why the rest is not."""
    import json
    from crowd_data import inventory as INV
    print(json.dumps(INV.run(cfg, data_root(cfg)), indent=1, default=str))


def cmd_event_objects(cfg, a):
    """Reader labels -> Day 0 price objects -> pooled cells -> counted odds + dashboard cards. Free, no AI."""
    import json
    from crowd_data import event_objects as EO, corpus as CORPUS
    need(cfg, "driver_lab.event_objects.enabled")
    root, S = data_root(cfg), EO.settings(cfg)
    store = root / "store"
    feed = RF.build(cfg, root)
    if S.get("ai_only"):
        feed = feed[feed["ticker"].isin(set(CORPUS.ai_race_tickers(cfg)))]
    if (cfg["driver_lab"].get("good_events") or {}).get("enabled"):          # rule-based good side, not reader-validated
        from crowd_data import good_events as GE
        good = GE.build(cfg, root, sorted(set(CORPUS.ai_race_tickers(cfg)) if S.get("ai_only") else set(feed["ticker"])))
        feed = pd.concat([feed, good], ignore_index=True)
    macro, R, M, C = load_macro(cfg), reg_settings(cfg), MR.settings(cfg), DR.settings(cfg)
    bench = _rets(store, C["benchmark"])
    objs, gaps, frames, aux = [], [], {}, {}
    quiet_ = {}                                      # per-ticker |abnormal move| on QUIET days: the as-of move scale reads only the earlier part of this
    from crowd_data import league_blind as _LB
    uni_names = set(_LB.frozen_universe(cfg)["ticker"]) if (cfg.get("league") or {}).get("universe_ai") else set()
    if uni_names:                                                       # one live universe: the frozen names plus the pillar names the news reads (everything else stays on disk, out of the table)
        feed = feed[feed["ticker"].isin(uni_names | set(cfg["league"]["anchor"]["pillars"]["named"]))]
    by_t = {t: g for t, g in feed.groupby("ticker")}
    for t in sorted(set(by_t) | uni_names):                  # frozen AI-only names with no 8-K events (foreign filers: TSM, ASML, ARM) still get a day row: prices, IV, headlines, earnings
        rows = by_t.get(t, feed.iloc[0:0])
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            gaps.append(f"{t}: no stock prices ({len(rows)} labelled events skipped)")
            continue
        stock = pd.read_parquet(sp)
        ep = store / "earnings" / f"{t}.parquet"
        earn = pd.read_parquet(ep) if ep.exists() else None
        fil = read_filings(root, t)
        earn = earnings_from_8k(fil, earn, cfg)
        day = MR.daily_frame(stock, cfg)
        day["abn"] = day["ret"] - (day["date"].map(bench) if bench is not None and t != C["benchmark"] else 0.0)
        closes = pd.Series(pd.to_numeric(stock["close"], errors="coerce").values, index=pd.to_datetime(stock["date"]))
        raw_o = read_options(store, t, cfg)
        opt = MR.option_frame(raw_o, closes, cfg)
        day = day.merge(opt[["date", "iv_atm"]], on="date", how="left") if len(opt) else day.assign(iv_atm=np.nan)
        q = day.merge(tag(day["date"], earn, macro, fil, cfg, macro_window=tuple(R["tight_macro_window"])), on="date")
        q = q[q["regime"] == "QUIET"]
        base = float(q["abn"].abs().mean()) if len(q) else np.nan
        frames[t] = (day, base)
        if t in uni_names:                                   # why a frozen name has (or has no) row: printed for every one, so a silent drop is never a guess
            print(f"UNIVERSE NAME {t}: day rows {len(day)}, quiet days {len(q)}, move scale {base if base == base else 'none'}, filings {0 if fil is None else len(fil)}, "
                  f"earnings rows {0 if earn is None else len(earn)}, option rows {0 if raw_o is None else len(raw_o)}, labelled events {len(rows)}"
                  + ("" if (len(day) >= 60 and base == base and base > 0) else "  -> NO ROW: needs 60+ days and a move scale"))
        quiet_[t] = pd.Series(q["abn"].abs().to_numpy(), index=pd.DatetimeIndex(q["date"]))
        if (cfg["driver_lab"].get("chart_view") or {}).get("enabled") or (cfg["driver_lab"].get("timeline_model") or {}).get("enabled"):
            from crowd_data import chart_data as CH
            CV = CH.settings(cfg)
            pcr = None
            if raw_o is not None and len(raw_o) and {"type", "volume", "date"} <= set(raw_o.columns):
                vv = raw_o.assign(date=pd.to_datetime(raw_o["date"]), volume=pd.to_numeric(raw_o["volume"], errors="coerce"))
                pv = vv[vv["type"].astype(str).str.upper().str.startswith("P")].groupby("date")["volume"].sum(min_count=1)
                cv_ = vv[vv["type"].astype(str).str.upper().str.startswith("C")].groupby("date")["volume"].sum(min_count=1)
                pcr = (pv / cv_).where(cv_ > 0).dropna()
            filed = pd.DatetimeIndex(pd.to_datetime(fil["filed"])) if fil is not None and len(fil) else None
            talk_df = None
            _tn, _tr = root / "store" / "talk" / "finnhub_news" / f"{t}.parquet", root / "store" / "talk" / "finnhub_reco" / f"{t}.parquet"
            if _tn.exists() or _tr.exists():
                from crowd_data import talk_sources as TS_
                talk_df = TS_.talk_features(pd.DatetimeIndex(day["date"]), pd.read_parquet(_tn) if _tn.exists() else None, filed,
                                            pd.read_parquet(_tr) if _tr.exists() else None)
            aux[t] = (CH.volume_x(stock, CV["volume_window"]), CH.iv_percentile(day.set_index("date")["iv_atm"], CV["iv_min_prior"]), earn, pcr, filed, talk_df)
        objs.append(EO.build(rows, day, base, fil, cfg, t))
    objs = pd.concat(objs, ignore_index=True) if objs else pd.DataFrame(columns=EO.COLS)
    cells = EO.cells(objs, cfg)
    out = store / "driver_lab" / "events"
    out.mkdir(parents=True, exist_ok=True)
    objs.to_parquet(out / "event_objects.parquet", index=False)
    cells.to_parquet(out / "event_cells.parquet", index=False)
    dtypes = EO.day_types(objs, cfg)
    dtypes.to_parquet(out / "event_day_types.parquet", index=False)
    from crowd_data import timelines as TL, event_tickets as ETK, explainer as EX
    reg_df = pd.DataFrame(columns=["date", "semis_up", "market_up", "rel20"])
    if aux:
        from crowd_data import chart_data as CH
        _p = lambda k: (pd.read_parquet(store / "stocks" / f"{k}.parquet") if (store / "stocks" / f"{k}.parquet").exists() else None)
        reg_df = CH.regime_series(_p("SMH"), _p("SPY"), cfg)
    cards = []
    for _, r in objs.sort_values("day0", ascending=False).iterrows():
        cd = EO.card(r, objs, cells, cfg)
        ex = EX.explain(cd)
        bad = EX.validate(ex, cd)
        cd["explain"] = None if bad else ex                # a text that fails its own check is never shown
        if cd["ticker"] in aux:
            from crowd_data import chart_data as CH
            vx_, ivp_, earn_, *_ = aux[cd["ticker"]]
            cd["context"] = CH.context_at(cd["day0"], vx_, ivp_, reg_df, earn_)
        if bad:
            gaps.append(f"explainer refused {cd['ticker']} {cd['day0']}: {bad}")
        cards.append(cd)
    timelines = {}
    if (cfg["driver_lab"].get("timelines") or {}).get("enabled"):
        for t, (day, base) in frames.items():
            tl = TL.build(day, objs[objs["ticker"] == t], base, cfg)
            timelines[t] = {"gauge": TL.gauge(tl, cfg), "segments": TL.segments(tl, cfg["driver_lab"]["timelines"]["show_days"])}
    tickets = None
    if (cfg["driver_lab"].get("event_tickets") or {}).get("enabled"):
        led = ETK.update(cfg, root, objs, calgary())
        tickets = ETK.score(led)
        tickets["recent"] = json.loads(led.sort_values("day0", ascending=False).head(30)[["ticker", "day0", "call", "reasons", "status", "realized_5d_pct", "implied_5d_pct", "min_expiry_days", "exit_rule"]].to_json(orient="records", date_format="iso"))
    charts = {}
    if aux and timelines:
        from crowd_data import chart_data as CH
        idx = {(c["ticker"], c["day0"], c["category"]): i for i, c in enumerate(cards)}
        calls = {}
        if (cfg["driver_lab"].get("event_tickets") or {}).get("enabled"):
            calls = {(r.ticker, str(pd.Timestamp(r.day0).date())): r.call for r in led.itertuples()}
        by_t = {}
        for c in cards:
            by_t.setdefault(c["ticker"], []).append(c)
        for t, (day, base) in frames.items():
            if t in aux and t in timelines:
                tl = TL.build(day, objs[objs["ticker"] == t], base, cfg)
                heat = None
                if (cfg["driver_lab"].get("timeline_model") or {}).get("enabled"):
                    from crowd_data import timeline_model as TM
                    heat = TM.dataset(t, day, base, objs[(objs["ticker"] == t) & (objs["era"] == "ai_race")], aux[t][0], aux[t][2], reg_df, cfg, aux[t][1],
                                      {"iv_atm": day.set_index("date")["iv_atm"] if "iv_atm" in day else None, "pcr": aux[t][3], "filed": aux[t][4], "talk": aux[t][5]})
                charts[t] = CH.build(t, day, tl, by_t.get(t, []), idx, aux[t][0], aux[t][2], macro, calls, cfg, heat)
    tmodel = {}
    regime_spans = []
    blocks_df = pd.DataFrame()
    if aux and (cfg["driver_lab"].get("timeline_model") or {}).get("enabled"):
        from crowd_data import timeline_model as TM
        TMS = TM.settings(cfg)
        blocks_df = pd.DataFrame()
        if (cfg["driver_lab"].get("regime_blocks") or {}).get("enabled"):
            from crowd_data import regime_blocks as RB
            _sp = store / "stocks" / f"{RB.settings(cfg)['benchmark']}.parquet"
            blocks_df = RB.build(pd.read_parquet(_sp) if _sp.exists() else None, cfg)
            regime_spans = RB.spans(blocks_df, cfg) if len(blocks_df) else []
        tmodel = {"quick": TM.run(cfg, frames, aux, objs, reg_df, names=TMS["names"], blocks=blocks_df if len(blocks_df) else None),
                  "full": TM.run(cfg, frames, aux, objs, reg_df, blocks=blocks_df if len(blocks_df) else None)}
        if (TMS.get("mood") or {}).get("enabled"):
            q2 = TM.run(cfg, frames, aux, objs, reg_df, names=TMS["names"], blocks=blocks_df if len(blocks_df) else None, mood=True)
            q1 = tmodel["quick"]
            if q2["rating"] != "red" and q2["log_loss"]["model"] >= q1["log_loss"]["model"]:
                q2["rating"], q2["why"] = "red", "does not beat trial 1 on the same rows (" + q2["why"] + ")"
            tmodel["quick2"] = q2
            if q2["rating"] != "red":
                f2 = TM.run(cfg, frames, aux, objs, reg_df, blocks=blocks_df if len(blocks_df) else None, mood=True)
                if f2["rating"] != "red" and f2["log_loss"]["model"] >= tmodel["full"]["log_loss"]["model"]:
                    f2["rating"], f2["why"] = "red", "does not beat trial 1 on the same rows (" + f2["why"] + ")"
                tmodel["full2"] = f2
            else:
                tmodel["full2"] = {"rating": "red", "why": "quick test RED, full run parked (pre-registered)", "n_train": 0, "n_test": 0, "parked": True}
        if (TMS.get("mood") or {}).get("talk") and tmodel.get("full2", {}).get("n_test"):
            base2 = tmodel["quick2"]
            q3 = TM.run(cfg, frames, aux, objs, reg_df, names=TMS["names"], blocks=blocks_df if len(blocks_df) else None, mood=True, talk=True)
            if q3["rating"] != "red" and q3["log_loss"]["model"] >= base2["log_loss"]["model"]:
                q3["rating"], q3["why"] = "red", "does not beat trial 2 on the same rows (" + q3["why"] + ")"
            tmodel["quick3"] = q3
        for k, v in tmodel.items():
            if v.get("regime_views"):
                print(f"REGIME VIEWS {k}: " + "; ".join(f"{n} {w.get('days')} days {w.get('log_loss', w.get('note'))}" for n, w in v["regime_views"].items()))
            print(f"TIMELINE MODEL {k} {v['rating'].upper()}: {v['why']} | n_train {v['n_train']} n_test {v['n_test']} | log loss {v.get('log_loss')}")
    story = {}
    exo, ex, lh = pd.DataFrame(), None, pd.DataFrame()
    if aux and (cfg["driver_lab"].get("story_chains") or {}).get("enabled"):
        from crowd_data import story_chains as SC, filing_text as FT
        SS = SC.settings(cfg)
        ai_t = sorted(frames)
        read_docs = lambda r_, t_, a_: FT._read_cache(r_, t_, a_)
        smh_r = _rets(store, "SMH")
        bl = blocks_df
        fil_cache = {t_: read_filings(root, t_) for t_ in ai_t}
        ex = SC.exit_events(root, ai_t, cfg, lambda r_, t_: fil_cache.get(t_), read_docs)
        def cat(r):
            if r.role == "CEO":
                return "CEO_EXIT_SURPRISE" if r.kind == "SURPRISE" else "CEO_EXIT_PLANNED"
            if r.role == "CFO":
                return "CFO_EXIT_SURPRISE" if r.kind == "SURPRISE" else "CFO_EXIT_PLANNED"
            return "OTHER_EXEC_EXIT"
        exo = SC.build_objects(ex, ["role", "kind"], frames, aux, smh_r, bl if bl is not None and len(bl) else None,
                               {k: v for k, v in fil_cache.items() if v is not None}, cfg, cat)
        lh = SC.legal_hits(root, ai_t, cfg, lambda r_, t_: fil_cache.get(t_), read_docs)
        lgo = SC.build_objects(lh.drop_duplicates(subset=["accession", "step"]), ["step"], frames, aux, smh_r, bl if bl is not None and len(bl) else None,
                               {k: v for k, v in fil_cache.items() if v is not None}, cfg, lambda r: "REGULATOR_OR_LEGAL_ACTION")
        recent = []
        if len(exo):
            for _, r in exo.sort_values("day0", ascending=False).head(60).iterrows():
                recent.append({"ticker": r["ticker"], "day0": str(pd.Timestamp(r["day0"]).date()), "role": r["role"], "kind": r["kind"],
                               "x0": None if pd.isna(r["x0"]) else round(float(r["x0"]), 2), "fwd_1_5": None if pd.isna(r["fwd_1_5"]) else round(float(r["fwd_1_5"]), 2),
                               "era": r["era"], "blocks": r.get("blocks"), "volume_x": None if pd.isna(r.get("volume_x")) else round(float(r["volume_x"]), 1),
                               "analogs": SC.analogs(r, exo)})
        pairs = []
        for a_, b_ in SS["worked_pairs"]:
            pa = [x for x in recent if x["ticker"] == a_][:1]
            pb = [x for x in recent if x["ticker"] == b_][:1]
            pairs.append({"pair": [a_, b_], "examples": pa + pb, "both": bool(pa and pb)})
        step_stats = SC.summarize(lgo, ["step", "era"], cfg) if len(lgo) else []
        story = {"taxonomy": SC.taxonomy_table(objs, cfg),
                 "exits": {"filings_without_cached_text": int(ex.attrs.get("no_text", 0)), "found": int(len(ex)),
                           "cells": SC.summarize(exo, ["role", "kind", "era"], cfg) if len(exo) else [], "recent": recent, "worked_pairs": pairs},
                 "legal": {"hits": int(len(lh)), "steps": step_stats, "transitions": SC.transitions(lh, cfg) if len(lh) else {"by_step": {}, "pairs": 0},
                           "paper_vs_talk": "every step here comes from a filing (paper); talk steps wait for the Finnhub headlines"}}
        print(f"STORY exits found {story['exits']['found']} (no cached text for {story['exits']['filings_without_cached_text']}), legal hits {story['legal']['hits']}, legal transitions {story['legal']['transitions']['pairs']}")
    case = {}
    if aux and (cfg["driver_lab"].get("case_paths") or {}).get("enabled"):
        from crowd_data import case_paths as CP
        CPS = CP.settings(cfg)
        bl_ = blocks_df if blocks_df is not None and len(blocks_df) else None
        paths = CP.event_paths(objs, frames, aux, bl_, cfg)
        exit_paths = CP.event_paths(exo, frames, aux, bl_, cfg) if len(exo) else pd.DataFrame()
        cats = CP.category_table(paths, cfg)
        cones = 0
        for t_, ch_ in charts.items():
            ev_ = objs[(objs["ticker"] == t_) & (objs["tier"] != "watch")].sort_values("day0")
            if ev_.empty or not ch_:
                continue
            e_ = ev_.iloc[-1]
            if pd.isna(e_["i"]) or pd.Timestamp(e_["day0"]) < pd.Timestamp(ch_["dates"][0]):
                continue
            cn = CP.cone(paths, e_["pool"], e_["tier"], e_["era"], t_, e_["day0"], cfg)
            if cn:
                dd_ = frames[t_][0]
                cn["event"] = {"day0": str(pd.Timestamp(e_["day0"]).date()), "tier": e_["tier"], "category": e_["category"]}
                cn["base_date"] = str(pd.Timestamp(dd_["date"].iloc[int(e_["i"]) - 1]).date())
                cn["base_close"] = round(float(dd_["adj_close"].iloc[int(e_["i"]) - 1]), 2)
                ch_["cone"] = cn
                cones += 1 if cn.get("bands") else 0
        st_ = CPS["sample_ticker"]
        sample = {}
        if st_ in frames:
            fil_ = read_filings(root, st_)
            sample = CP.sample_timeline(st_, fil_, lambda r_, t__, a_: FT._read_cache(r_, t__, a_), root, objs[objs["ticker"] == st_], ex, aux[st_][2], macro, cfg)
            ch_ = charts.get(st_) or {}
            net_ = next((x for x in reversed(ch_.get("net") or []) if x is not None), None)
            fear_ = next((x for x in reversed(ch_.get("fear") or []) if x is not None), None)
            sample["mismatch"] = CP.mismatch(net_, fear_)
            sample["latest"] = {"net_dose": net_, "fear_percentile": fear_}
            ev_ = objs[(objs["ticker"] == st_) & (objs["tier"] != "watch")].sort_values("day0")
            if len(ev_):
                from crowd_data import event_tickets as ETK2
                e_ = ev_.iloc[-1]
                cl_ = cells[(cells["pool"] == e_["pool"]) & (cells["tier"] == e_["tier"]) & (cells["era"] == e_["era"])]
                call_, why_ = ETK2.decide(e_, cl_.iloc[0] if len(cl_) else None, cfg)
                sample["paper_call"] = {"call": call_, "reasons": why_, "event_day0": str(pd.Timestamp(e_["day0"]).date()), "note": "display only, not logged to the ticket ledger"}
        case = {"categories": cats, "sample": sample, "proof": CP.proof(paths, exit_paths, cfg), "events_with_paths": int(len(paths)), "cones": cones}
        print(f"CASE PATHS {len(paths)} event paths, {len(cats)} category cells, {cones} cones, proof: {case['proof'].get('verdict', case['proof'].get('status'))}")
    uni, gr, hidden = {}, {}, []
    spill_ = {}
    if (cfg["driver_lab"].get("universe") or {}).get("enabled"):
        from crowd_data import universe as UNI
        uni = UNI.table(cfg, root, sorted(UNI.shown(cfg)))
        an_ = UNI.anchors(cfg)
        last_ = pd.Timestamp(calgary()[:10])
        for t_, ch_ in charts.items():
            if not ch_:
                continue
            first_ = pd.Timestamp(ch_["dates"][0])
            for r_ in an_[an_["ticker"] == t_].itertuples():
                if first_ <= r_.date <= last_ + pd.Timedelta(days=60):
                    ch_.setdefault("anchors", []).append({"date": str(r_.date.date()), "kind": "listing", "upcoming": bool(r_.date > last_), "name": f"{r_.kind}: {r_.detail}", "status": r_.status})
    edge_pairs_ = None
    if aux and (cfg["driver_lab"].get("graph") or {}).get("enabled"):
        from crowd_data import graph as GR, relations as RL2
        keep_ = UNI.shown(cfg) if uni else set(frames)
        edges_ = GR.all_edges(cfg, RL2.read_relations(root), keep_)
        snap_ = GR.snapshot(root, cfg, edges_)
        gframes_ = dict(frames)
        for e_ in edges_:                                  # followers with a price file but no labelled events (e.g. ANT, CBRS) still get measured
            for t_ in (e_["src"], e_["dst"]):
                sp_ = store / "stocks" / f"{t_}.parquet"
                if t_ not in gframes_ and sp_.exists():
                    d_ = MR.daily_frame(pd.read_parquet(sp_), cfg)
                    d_["abn"] = d_["ret"] - d_["date"].map(bench)
                    gframes_[t_] = (d_, float(d_["abn"].abs().mean()))
        smh_g = _rets(store, cfg["driver_lab"]["graph"]["sector_benchmark"])
        block_days_ = set(pd.to_datetime(blocks_df.loc[blocks_df.drop(columns="date").gt(0).any(axis=1), "date"])) if blocks_df is not None and len(blocks_df) else None
        measured_ = [GR.measure_edge(e_, objs, gframes_, cfg, smh_g, block_days_) for e_ in edges_]
        spill_ = GR.spill_series(objs, gframes_, measured_, cfg)
        for t_, ch_ in charts.items():
            if ch_ and t_ in spill_:
                ss_ = spill_[t_].reindex(pd.to_datetime(ch_["dates"]))
                ch_["spill"] = [None if pd.isna(x) else round(float(x), 3) for x in ss_]
        edge_pairs_ = GR.edge_pairs(edges_)
        gr = {"version": snap_["version"], "hash": snap_["hash"], "edges": measured_, "non_traded": cfg["driver_lab"]["graph"]["non_traded"],
              "proof": list({(m_["src"], m_["dst"]): m_ for m_ in reversed(measured_) if [m_["src"], m_["dst"]] in cfg["driver_lab"]["graph"]["proof_pairs"]}.values()),
              "spill_followers": sorted(spill_),
              "propagation": GR.propagation_latest(objs, gframes_, [e_ for e_ in edges_ if e_["status"] != "unverified" or True], cfg),
              "counts": {st_: sum(1 for e_ in edges_ if e_["status"] == st_) for st_ in ("verified", "reported", "sec_10k", "unverified")}}
        print(f"GRAPH v{gr['version']} {len(edges_)} edges {gr['counts']}, measured {sum(1 for m_ in measured_ if m_.get('lags'))}")
    mag = {}
    if case and (cfg["driver_lab"].get("magnitude") or {}).get("enabled"):
        from crowd_data import magnitude as MG
        smh_m = _rets(store, "SMH")
        feat = MG.features(paths, frames, smh_m, root, cfg)
        efeat = MG.features(exit_paths, frames, smh_m, root, cfg) if len(exit_paths) else pd.DataFrame()
        wide = MG.wide_abn_frame(frames)
        cond = MG.conditioning_test(feat, cfg)
        rel = 0
        for t_, ch_ in charts.items():
            cn_ = (ch_ or {}).get("cone")
            if not cn_ or not cn_.get("event"):
                continue
            ev_ = objs[(objs["ticker"] == t_) & (objs["day0"] == pd.Timestamp(cn_["event"]["day0"])) & (objs["category"] == cn_["event"]["category"])]
            if ev_.empty:
                continue
            rc_ = MG.related_cone(paths, feat, ev_.iloc[0].to_dict(), wide, cfg, edge_pairs_)
            if rc_:
                cn_["related"] = rc_
                rel += 1
        mag = {"conditioning": cond, "groups": MG.group_table(feat, cfg), "capture": MG.capture_table(objs, frames, wide, cfg),
               "exit_split": MG.exit_split(efeat, cfg) if len(efeat) else {"n": 0, "status": "too few exits"},
               "coverage": {k: round(float(feat[c].notna().mean()), 3) for k, c in (("size", "mcap_usd_b"), ("pre_vol", "pre_vol20"), ("momentum", "momentum20"), ("beta", "beta_smh"))} | {"layer": round(float((feat["layer"] != "unavailable").mean()), 3)},
               "related_cones": rel, "parked": cfg["driver_lab"]["magnitude"]["parked"], "events": int(len(feat))}
        print("MAGNITUDE " + "; ".join(f"{k} {v.get('rating', '?').upper()} {v.get('why', '')}" for k, v in cond["sides"].items()) + f" | coverage {mag['coverage']} | related cones {rel}")
    integration = []
    if aux and tmodel and case and ((cfg["driver_lab"].get("timeline_model") or {}).get("cells") or {}).get("enabled"):
        from crowd_data import day_cells as DC, timeline_model as TM4
        T4 = TM4.settings(cfg)
        smh_c = _rets(store, "SMH")
        chain_ = DC.chain_table(lh, ex)
        cone_ = DC.cone_medians(paths, cfg)
        cellx = {t_: DC.extras(t_, frames[t_][0], cfg, root, smh_c, spill_.get(t_), chain_, cone_) for t_ in frames if t_ in aux}
        blk_ = blocks_df if len(blocks_df) else None
        q4 = TM4.run(cfg, frames, aux, objs, reg_df, names=T4["names"], blocks=blk_, mood=True, talk=True, use_cells=True, cellx=cellx)
        base2_ = tmodel.get("quick2")
        if base2_ and q4["rating"] != "red" and q4["log_loss"]["model"] >= base2_["log_loss"]["model"]:
            q4["rating"], q4["why"] = "red", "does not beat trial 2 on the same rows (" + q4["why"] + ")"
        tmodel["quick4"] = q4
        if q4["rating"] != "red":
            f4 = TM4.run(cfg, frames, aux, objs, reg_df, blocks=blk_, mood=True, talk=True, use_cells=True, cellx=cellx)
            if f4["rating"] != "red" and tmodel.get("full2") and f4["log_loss"]["model"] >= tmodel["full2"]["log_loss"]["model"]:
                f4["rating"], f4["why"] = "red", "does not beat trial 2 on the same rows (" + f4["why"] + ")"
            tmodel["full4"] = f4
        else:
            tmodel["full4"] = {"rating": "red", "why": "quick test RED, full run parked (pre-registered)", "n_train": 0, "n_test": 0, "parked": True}
        raw_, _bc = TM4.build_table(cfg, frames, aux, objs, reg_df, None, blk_, cellx)
        if uni:
            raw_ = raw_[raw_["ticker"].isin(UNI.shown(cfg))]
        prep_ = TM4.prepare_cells(raw_, cfg)
        from crowd_data import paper_export as PEX
        print("PAPER DESK EXPORT " + str(PEX.export(prep_, cfg, root)))     # the paper desk reads exactly this table (C7)
        # the same table with the move scale and news decay measured only from EARLIER rows (blind training reads this one; the live paper desk keeps the table above)
        TMc = TM4.settings(cfg)
        frames_a = {t_: (d_, TM4.asof_base(d_, quiet_[t_], int(TMc["horizon"]), int(TMc["asof"]["min_quiet_days"]))) for t_, (d_, _b) in frames.items() if t_ in quiet_}
        raw_a, _bca = TM4.build_table(cfg, frames_a, aux, objs, reg_df, None, blk_, cellx, asof=True)
        if uni:
            raw_a = raw_a[raw_a["ticker"].isin(UNI.shown(cfg))]
        print("PAPER DESK EXPORT AS-OF " + str(PEX.export_asof(TM4.prepare_cells(raw_a, cfg), cfg, root)))
        inputs_ = set(TM4.OTHER) | set(TM4.MOOD) | set(TM4.TALK) | set(T4["mood"]["interactions"]) | {"good_p", "bad_p", "net_dose", "storm"} | \
            set(c for c in prep_.columns if c in T4["cells"]["features"] or c.startswith("layer_") or c in T4["cells"]["interactions"])
        integration = DC.audit(raw_, inputs_, cfg)
        print("INTEGRATION " + "; ".join(f"{r_['factor']} {'linked' if r_['linked'] else 'NOT linked'} {r_['coverage']:.0%} {r_['rating'].upper()}" for r_ in integration))
    patterns = CH.pattern_table(objs, frames, cfg, EO.settings(cfg)["min_n_odds"]) if aux else []
    section_map = []
    if (cfg["driver_lab"].get("section_tests") or {}).get("enabled"):
        from crowd_data import section_tests as ST
        section_map = ST.run(cfg, objs, cells, timelines, tickets, cards)
        if charts:
            from crowd_data import chart_data as CH
            section_map += CH.tests(cfg, charts, cards)
        if tmodel:
            for k, name in (("quick", "Timeline model, quick test on NVDA/AMD/SMCI"), ("full", "Timeline model, all AI-race tickers"),
                            ("quick2", "Trial 2 (emotion layer), quick test on NVDA/AMD/SMCI"), ("full2", "Trial 2 (emotion layer), all AI-race tickers"),
                            ("quick3", "Trial 3 (talk + analyst layer), quick test on NVDA/AMD/SMCI"),
                            ("quick4", "Trial 4 (one unified cell table: every factor), quick test on NVDA/AMD/SMCI"), ("full4", "Trial 4 (one unified cell table), all AI-race tickers")):
                if k not in tmodel:
                    continue
                v = tmodel[k]
                section_map.append({"section": {"quick": "8a", "full": "8b", "quick2": "9a", "full2": "9b", "quick3": "10g", "quick4": "15a", "full4": "15b"}[k], "name": name + " (paper only, never default)", "rating": v["rating"],
                                    "why": f"{v['why']}. Test log loss {v.get('log_loss')}, confident-day hit rate {v.get('confident_hit_rate')} on {v.get('confident_days')} days",
                                    "numbers": {"n_train": v["n_train"], "n_test": v["n_test"]}})
        if tmodel and (cfg["driver_lab"].get("regime_blocks") or {}).get("enabled"):
            RBS = cfg["driver_lab"]["regime_blocks"]
            vs = (tmodel["full"].get("regime_views") or {})
            def _beats(v):
                if not v or "log_loss" not in v or v["days"] < RBS["min_view_days"]:
                    return None
                l = v["log_loss"]
                return bool(l["model"] < min(l["coin"], l["counted_odds"]))
            a, b_, c_ = _beats(vs.get("all_days")), _beats(vs.get("block_days")), _beats(vs.get("excluding_block_days"))
            if not regime_spans:
                r8, w8 = "red", "regime blocks could not be built (benchmark prices missing)"
            elif a and c_:
                r8, w8 = "green", "model beats coin and counted odds with and without block days"
            elif a is False and c_ is False:
                r8, w8 = "red", "model does not beat coin and counted odds with or without block days"
            else:
                r8, w8 = "yellow", f"mixed or thin: all days {a}, block days {b_}, excluding block days {c_} (None = under {RBS['min_view_days']} days)"
            section_map.append({"section": "8c", "name": "Regime blocks (COVID, rate shock, tariff war) as parent state, AI race primary",
                                "rating": r8, "why": w8 + ". Blocks: " + ", ".join(f"{x['label']} {x['start']}" + (f" to {x['end']}" if x['end'] else " (running)") for x in regime_spans) +
                                "; block flags enter the model only with 60+ training sessions", "numbers": {"views": {k: v.get("days") for k, v in vs.items()}}})
        if tmodel:
            cov = (tmodel["full"].get("mood_coverage") or {})
            def _r(c):
                return "green" if c >= 0.8 else ("yellow" if c >= 0.2 else "red")
            facs = [("9c", "Fear: IV percentile", "fear_iv_percentile", "our option store; thin outside names with options history"),
                    ("9d", "Fear: put/call tilt", "put_call_ratio", "our stored option volumes (same store the Crowd Signal model reads)"),
                    ("9e", "Fear: IV run-up into the next anchor ('priced in')", "iv_runup_into_anchor", "only counted in the 10 sessions before earnings, so thin by design"),
                    ("9f", "Attention: abnormal volume", "abnormal_volume", "stored prices"),
                    ("9g", "Attention: filing bursts", "filing_bursts", "stored SEC filing dates"),
                    ("9h", "Sector mood: SMH trend and chips vs market", "sector_mood", "stored SMH/SPY prices"),
                    ("9i", "Novelty: first vs repeat event type", "novelty_first_days", "reader tags (share of days inside a first-of-type window)")]
            for sec, nm, key, src in facs:
                c = cov.get(key)
                if c is None:
                    continue
                rt = _r(c) if key not in ("iv_runup_into_anchor", "novelty_first_days") else ("yellow" if key == "iv_runup_into_anchor" else "green")
                section_map.append({"section": sec, "name": "Emotion factor: " + nm, "rating": rt, "why": f"live on {c:.0%} of ticker-days; source: {src}", "numbers": {"coverage": c}})
            sd = cov.get("storm_days")
            if sd is not None:
                section_map.append({"section": "9j", "name": "Emotion factor: storm (regime block)", "rating": "yellow",
                                    "why": f"{sd:.1%} of ticker-days sit inside a block; blocks are short, only a flag, and enter the model only with 60+ training sessions", "numbers": {"coverage": sd}})
            th, ab = cov.get("talk_headlines"), cov.get("analyst_buy_pct")
            ape_days = len(list((root / "store" / "talk" / "apewisdom").glob("*.parquet"))) if (root / "store" / "talk" / "apewisdom").exists() else 0
            def _tr(c, thin=0.2):
                return "red" if not c else ("yellow" if c < 0.8 else "green")
            section_map += [
                {"section": "10a", "name": "Talk: Finnhub company-news headlines (about 1 year, free key)", "rating": _tr(th),
                 "why": f"live on {th:.0%} of ticker-days in the model span" if th else "no headline cache reaches the table: run `talk-fetch --walk` on the PC (free Finnhub key is set there; 30 calls a minute)", "numbers": {"coverage": th or 0}},
                {"section": "10b", "name": "Paper vs talk: headlines on days with no SEC filing", "rating": "yellow" if th else "red",
                 "why": "built on the headline cache: talk = headline with no filing that day or the day before; only as deep as the 1-year headline history" if th else "waits for the headline cache", "numbers": {}},
                {"section": "10c", "name": "Analyst Buy % (Finnhub recommendation trends)", "rating": _tr(ab),
                 "why": f"live on {ab:.0%} of ticker-days (value known with a 31-day lag, no look-ahead)" if ab else "unverified until the free key is probed (`talk-probe`); RED if refused", "numbers": {"coverage": ab or 0}},
                {"section": "10d", "name": "Crowd mentions: ApeWisdom Reddit (forward-only)", "rating": "yellow" if ape_days else "red",
                 "why": f"collecting since the first snapshot, {ape_days} days so far; too short for any test" if ape_days else "collector built, not running yet (starts with the daily chain after merge); terms and rate limit not published, one polite pull a day", "numbers": {"days": ape_days}},
                {"section": "10e", "name": "Crowd bullish %: StockTwits", "rating": "red", "why": "its terms bar automated access without written authorization; parked, needs your call", "numbers": {}},
                {"section": "10f", "name": "Sentiment momentum: MarketAux scores", "rating": "red", "why": "free plan is 25 requests a day and 3 articles a request: too small for 56 tickers; parked", "numbers": {}}]
            section_map.append({"section": "9o", "name": "Calendar heatmap: net dose and mood per day, click for factors and similar days", "rating": "green" if charts else "red",
                                "why": f"{len(charts)} tickers drawn" if charts else "no chart data", "numbers": {"tickers": len(charts)}})
        if story:
            SS = cfg["driver_lab"]["story_chains"]
            tx = story["taxonomy"]
            section_map.append({"section": "11a", "name": "Tech event taxonomy (step-by-step classes, frozen mapping)", "rating": "green" if sum(t_["events_ai_race"] for t_ in tx) else "yellow",
                                "why": f"{len(tx)} classes mapped from reader categories and 8-K items; labelled AI-race events per class: " + ", ".join(f"{t_['cls']} {t_['events_ai_race']}" for t_ in tx),
                                "numbers": {"classes": len(tx)}})
            ex_ = story["exits"]
            cells_ = [c_ for c_ in ex_["cells"] if c_["era"] == "ai_race"]
            planned = sum(c_["closed"] for c_ in cells_ if c_["kind"] == "PLANNED")
            surprise = sum(c_["closed"] for c_ in cells_ if c_["kind"] == "SURPRISE")
            earned = any(c_["p_up"] is not None and (c_["band"][0] > 0.5 or c_["band"][1] < 0.5) for c_ in cells_)
            if not ex_["found"]:
                r_, w_ = "red", f"no departures found ({ex_['filings_without_cached_text']} 5.02 filings have no cached text)"
            elif earned:
                r_, w_ = "green", "a leader-exit group has 30+ closed cases and its band excludes 50%"
            else:
                r_, w_ = "yellow", "counted, thin: odds shown only at 30+ closed cases"
            section_map.append({"section": "11b", "name": "Leader exit worked example (CEO / CFO / chair, planned vs surprise, AI-race era)", "rating": r_,
                                "why": f"{ex_['found']} departures found in cached 5.02 text ({ex_['filings_without_cached_text']} filings had no cached text); AI-race closed cases: {planned} planned, {surprise} surprise. {w_}",
                                "numbers": {"found": ex_["found"], "planned": planned, "surprise": surprise}})
            lg = story["legal"]
            seen_steps = sum(1 for v_ in lg["transitions"]["by_step"].values() if v_["n"])
            section_map.append({"section": "11c", "name": "Legal / government chain rails (probe, subpoena, referral, charges, verdict)", "rating": "yellow" if lg["hits"] else "red",
                                "why": f"{lg['hits']} ladder hits in cached 8-K text, {lg['transitions']['pairs']} observed step-to-step transitions; talk steps wait for headlines. Template with counts, thin on purpose",
                                "numbers": {"hits": lg["hits"], "transitions": lg["transitions"]["pairs"]}})
            odds_any = any(v_["odds_shown"] for v_ in lg["transitions"]["by_step"].values())
            section_map.append({"section": "11d", "name": "Next-step odds (what usually comes after each step)", "rating": "green" if odds_any else ("yellow" if lg["transitions"]["pairs"] else "red"),
                                "why": "shown only where a step has 30+ observed transitions" if not odds_any else "at least one step has 30+ observed transitions",
                                "numbers": {"pairs": lg["transitions"]["pairs"], "steps_with_data": seen_steps}})
            section_map.append({"section": "11e", "name": "Upcoming anchors on the calendar (earnings, macro dates)", "rating": "yellow",
                                "why": "earnings and macro dates are drawn on each chart; hearing, subpoena and court dates are not known from our data (need the headline feed)", "numbers": {}})
        if case:
            ct_ = [c_ for c_ in case["categories"] if c_["era"] == "ai_race"]
            big_ = [c_ for c_ in ct_ if c_["n"] >= cfg["driver_lab"]["case_paths"]["cone_thin_below"]]
            section_map.append({"section": "12a", "name": "Per-category move table (day 0 / 5 / 20, drawdown, run-up, recovery, IV, volume, regime, layer)",
                                "rating": "green" if len(big_) >= 3 else ("yellow" if ct_ else "red"),
                                "why": f"{len(ct_)} AI-race cells, {len(big_)} with 30+ cases; thin cells are labelled; company size is a separate table (SEC cover-page shares x close, magnitude section), not a column here", "numbers": {"cells": len(ct_), "cells_30plus": len(big_)}})
            section_map.append({"section": "12b", "name": "Projection cone of similar past cases on the chart (counts, cases listed)",
                                "rating": "green" if case["cones"] >= 10 else ("yellow" if case["cones"] else "red"),
                                "why": f"{case['cones']} tickers have a cone from 5+ similar closed cases; a band of past cases, not a forecast; thin cones say so", "numbers": {"cones": case["cones"]}})
            sm_ = case.get("sample") or {}
            evs_ = sm_.get("events") or []
            found_ = sum(1 for e_ in evs_ if e_["found"])
            section_map.append({"section": "12c", "name": f"{cfg['driver_lab']['case_paths']['sample_ticker']} sample timeline (each step looked up in our filings)",
                                "rating": "green" if evs_ and found_ == len(evs_) else ("yellow" if found_ else "red"),
                                "why": f"{found_} of {len(evs_)} requested steps are in our data; the rest say 'not in data' (headline-only steps need the news feed). " + str(sm_.get("mismatch", "")),
                                "numbers": {"found": found_, "asked": len(evs_)}})
            pr_ = case.get("proof") or {}
            section_map.append({"section": "12d", "name": "Small-sample proof: CEO surprise exits + one good + one bad event, same pattern or wide spread?",
                                "rating": "yellow" if pr_.get("status") == "ok" and pr_.get("exit_cases", 0) >= 3 else "red",
                                "why": pr_.get("verdict", pr_.get("status", "no cases")) + f" ({pr_.get('exit_cases', 0)} exit cases; never more than yellow at this sample size)", "numbers": {"exit_cases": pr_.get("exit_cases", 0)}})
        if mag:
            cv_ = mag["coverage"]
            rg = lambda c, g=0.8, y=0.3: "green" if c >= g else ("yellow" if c >= y else "red")
            section_map += [
                {"section": "13a", "name": "Company layer (AI Complex Map) on each event", "rating": rg(cv_["layer"]), "why": f"{cv_['layer']:.0%} of events have a layer; layers are hand-mapped", "numbers": {"coverage": cv_["layer"]}},
                {"section": "13b", "name": "Company size: market cap (SEC cover-page shares x close)", "rating": "yellow" if cv_["size"] >= 0.3 else "red",
                 "why": f"{cv_['size']:.0%} of events have a size; shares are the filed cover-page count and prices are adjusted, so size is a close estimate (never green)" if cv_["size"] else "no share counts stored yet: run `shares-fetch` (SEC, 5/s)", "numbers": {"coverage": cv_["size"]}},
                {"section": "13c", "name": "Pre-event volatility, run-up and beta to SMH", "rating": rg(min(cv_["pre_vol"], cv_["momentum"], cv_["beta"])), "why": f"pre-vol {cv_['pre_vol']:.0%}, run-up {cv_['momentum']:.0%}, beta {cv_['beta']:.0%} of events (stored prices)", "numbers": cv_},
                {"section": "13d", "name": "Founder-led flag (hand-mapped, editable in config)", "rating": "yellow", "why": "hand-mapped by Claude for 8 names, unlisted = no; not verified against a source", "numbers": {}}]
            for side, k in (("good", "13e"), ("bad", "13f")):
                v = mag["conditioning"]["sides"].get(side, {})
                section_map.append({"section": k, "name": f"Magnitude spread after conditioning on layer x size x pre-vol ({side} side, test 2025+)", "rating": v.get("rating", "red"),
                                    "why": f"{v.get('why', 'no result')}; direction hit {v.get('direction_hit')} band {v.get('direction_band')}; raw IQR {v.get('iqr_raw')} vs after {v.get('iqr_after')} on {v.get('n_test')} test events (train {v.get('n_train')})",
                                    "numbers": {k_: v.get(k_) for k_ in ("n_train", "n_test", "ratio")}})
            es = mag["exit_split"]
            section_map.append({"section": "13g", "name": "CEO surprise exits: spread before vs after conditioning (descriptive)", "rating": "yellow" if es.get("status") == "ok" else "red",
                                "why": (f"{es['n']} exits, day-5 IQR {es['iqr_raw']} before vs {es['iqr_after']} after (ratio {es['ratio']}); too few for a train/test split" if es.get("status") == "ok" else "too few exits"), "numbers": {"n": es.get("n")}})
            section_map.append({"section": "13h", "name": "Relatedness-weighted similar cases (cone) and spillover capture per linked name", "rating": "yellow" if mag["related_cones"] or mag["capture"] else "red",
                                "why": f"{mag['related_cones']} cones weighted by relatedness; capture rates for {len(mag['capture'])} tickers (pairs with 8+ events)", "numbers": {"cones": mag["related_cones"], "capture_tickers": len(mag["capture"])}})
            section_map += [{"section": "13i", "name": "Valuation (P/S, P/E)", "rating": "red", "why": mag["parked"]["valuation"], "numbers": {}},
                            {"section": "13j", "name": "Positioning (short interest)", "rating": "red", "why": mag["parked"]["positioning"], "numbers": {}},
                            {"section": "13k", "name": "Analyst and headline emotion", "rating": "red", "why": mag["parked"]["analyst_and_headline"], "numbers": {}}]
        if uni:
            cor_ = uni["corrections"]
            nver_ = sum(1 for c_ in cor_ if c_["status"] == "verified")
            section_map.append({"section": "14a", "name": "Live-source audit of the universe (corrections table: old belief, verified fact, source, date)",
                                "rating": "green" if uni.get("audit") and not uni["audit_issues"] and nver_ else "yellow",
                                "why": f"{len(cor_)} corrections ({nver_} verified, {sum(1 for c_ in cor_ if c_['status'] == 'reported')} reported, {uni['unverified']} unverified and unused); SEC ticker/exchange check " +
                                       (f"ran {uni['audit']['made'][:10]}: {len(uni['audit_issues'])} names not in the SEC list" if uni.get("audit") else "has not run on this machine (`universe-audit`)"),
                                "numbers": {"corrections": len(cor_), "unverified": uni["unverified"]}})
            an2_ = uni["anchors"]
            section_map.append({"section": "14b", "name": "Listing, lock-up and index anchors drawn on the charts (each with a source and date)", "rating": "yellow" if an2_ else "red",
                                "why": f"{len(an2_)} anchors ({sum(1 for a_ in an2_ if a_['status'] == 'verified')} verified, {sum(1 for a_ in an2_ if a_['status'] == 'reported')} reported); lock-up dates come from a site citing the prospectus until EDGAR confirms",
                                "numbers": {"anchors": len(an2_)}})
            section_map.append({"section": "14c", "name": "Universe cut: only the AI tech complex is shown", "rating": "green",
                                "why": f"{len(UNI.shown(cfg))} names shown; hidden from the page: {', '.join(hidden) if hidden else 'none'} (data and exam anchors kept)", "numbers": {"hidden": len(hidden)}})
        if gr:
            has_ = lambda m_: bool(m_.get("lags")) or bool((m_.get("by_move_days") or {}).get("lags"))
            ms_ = [m_ for m_ in gr["edges"] if has_(m_)]
            gr_n = sum(1 for m_ in ms_ if m_.get("rating") == "green" or (m_.get("by_move_days") or {}).get("rating") == "green")
            gr_b = sum(1 for m_ in ms_ if (m_.get("rating") == "green" and m_.get("beyond_sector")) or ((m_.get("by_move_days") or {}).get("rating") == "green" and (m_.get("by_move_days") or {}).get("beyond_sector")))
            section_map.append({"section": "14d", "name": f"Relationship graph v{gr['version']} (money, customer, supplier, investor, competitor edges)", "rating": "yellow",
                                "why": f"{len(gr['edges'])} edges: {gr['counts']}; Oracle-Anthropic has no source and is unverified; Anthropic is a traded node (ANT, listed 2026-11-19), OpenAI and Nscale are non-traded", "numbers": gr["counts"]})
            section_map.append({"section": "14e", "name": "Edge spillover measured from price history (direction, size, lag; reader-event days and any big-move day)", "rating": "green" if gr_b else ("yellow" if ms_ else "red"),
                                "why": f"{len(ms_)} of {len(gr['edges'])} edges have 8+ source days; {gr_n} are green against the market, but only {gr_b} still move WITH the source after removing the chip sector (SMH): the rest is shared sector movement, not an edge-specific link",
                                "numbers": {"measured": len(ms_), "green_vs_market": gr_n, "green_beyond_sector": gr_b}})
            pf_ = gr["proof"]
            def _pf(m_):
                mv_ = m_.get("by_move_days") or {}
                sd_ = (mv_.get("splits") or {}).get("source_sharp_drop") or {}
                l0_ = next((l for l in (mv_.get("lags") or []) if l["lag"] == 0), {})
                return (f"{m_['dst']}: " + (f"{mv_['n']} big-move days, lag 0 {l0_.get('median_pct_with_source')}% with the source, same direction {l0_.get('same_dir_share')} band {l0_.get('band')}, sign {mv_.get('sign')}; "
                                            f"sharp drops n={sd_.get('n', 0)}" if mv_.get("lags") else (mv_.get("why") or m_.get("why") or "n/a")) + (" [thin history]" if m_.get("thin_history") else ""))
            section_map.append({"section": "14f", "name": "NVDA event spillover to MU, ORCL, AVGO, ANT (direction, %, lag, counts, bands)", "rating": "yellow" if any(has_(m_) for m_ in pf_) else "red",
                                "why": "; ".join(_pf(m_) for m_ in pf_), "numbers": {"edges": len(pf_)}})
            section_map.append({"section": "14g", "name": "Event propagation along the edges (latest big events)", "rating": "yellow" if gr["propagation"] else "red",
                                "why": f"{len(gr['propagation'])} recent source events with linked-name moves shown on /events", "numbers": {"events": len(gr["propagation"])}})
        if integration:
            cnt_ = {c_: sum(1 for r_ in integration if r_["rating"] == c_) for c_ in ("green", "yellow", "red")}
            section_map.append({"section": "15c", "name": "Integration audit: every factor in ONE ticker-day cell table, model reads only from it",
                                "rating": "green" if cnt_["red"] == 0 else ("yellow" if cnt_["green"] + cnt_["yellow"] >= cnt_["red"] else "red"),
                                "why": f"{len(integration)} factors: {cnt_['green']} green, {cnt_['yellow']} yellow, {cnt_['red']} red; {sum(1 for r_ in integration if r_['linked'])} linked into the cell model; reds are parked inputs or empty sources (table below)",
                                "numbers": cnt_})
        ok = [p for p in patterns if p["era"] == "ai_race" and "median_x" in p]
        section_map.append({"section": "7j", "name": "Pattern table: per-category decay (stacking and spillover parked)",
                            "rating": "green" if len(ok) >= 3 else ("yellow" if ok else "red"),
                            "why": f"{len(ok)} AI-race categories have 30+ cases for a decay curve; stacking uses the step-0 measured 0.56 (not re-measured here); spillover tags from step 1 are not joined per event yet, parked",
                            "numbers": {"curves": len(ok)}})
        for s in section_map:
            print(f"MAP {s['section']} {s['rating'].upper():6} {s['name']}: {s['why']}")
    rep = root / "reports"
    rep.mkdir(exist_ok=True)
    doc_out = ({"made": calgary(), "scope": "AI-race tickers, AI-race era first; pre-race shown separately",
                                                       "cells": json.loads(cells.to_json(orient="records")),
                                                       "day_types": json.loads(dtypes.to_json(orient="records")),
                                                       "timelines": timelines, "charts": charts, "patterns": patterns, "timeline_model": tmodel, "regime_spans": regime_spans, "story": story, "case_paths": case, "magnitude": mag, "integration": integration, "regime_now": (json.loads(reg_df.tail(1).to_json(orient="records", date_format="iso")) if len(reg_df) else None), "tickets": tickets, "map": section_map, "parked": cfg["driver_lab"].get("map_parked", []), "cards": cards, "universe": uni, "graph": gr})
    hidden = UNI.hide_doc(doc_out, cfg) if uni else []
    doc_out["hidden_tickers"] = hidden
    sp_ = rep / "league_structure.json"                       # Phase 1 board (league_run.py --task morning): pillar map + morning read; absent = section hidden
    if sp_.exists():
        try:
            doc_out["structure"] = json.loads(sp_.read_text())
        except ValueError:
            doc_out["structure"] = None
    (rep / "event_cards.json").write_text(json.dumps(doc_out, default=str))
    lines = ["# Event odds (counted, not trained)", "", f"Made {calgary()}. Pools frozen in config before any result. Odds appear only at "
             f"n >= {S['min_n_odds']} events with a closed 5-day outcome; thinner cells say so.", "",
             md_table(cells.fillna("").to_dict("records"), list(cells.columns)), "",
             "## Good vs bad vs mixed days (one row per ticker-day; good = rule-based, not reader-validated)", "",
             md_table(dtypes.fillna("").to_dict("records"), list(dtypes.columns)), ""] + [f"- GAP {g}" for g in gaps]
    (rep / "event_odds.md").write_text("\n".join(lines))
    print(f"{len(objs)} event objects, {int(cells['earns_odds'].sum())} of {len(cells)} cells earn odds -> {rep / 'event_odds.md'}")
    print(dtypes.to_string(index=False))
    print(cells[["era", "pool", "tier", "events", "events_current_reader", "events_older_reader", "with_outcome", "median_move", "median_n", "note"]].to_string(index=False))


def _talk_get(base, headers=None, params_extra=None):
    import requests

    def get(path, params):
        r = requests.get(base + path, params={**params, **(params_extra or {})}, headers={"User-Agent": "Ledger research (personal, non-commercial)", **(headers or {})}, timeout=60)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None
    return get


def _finnhub_get(cfg):
    import os
    F = cfg["driver_lab"]["talk_sources"]["finnhub"]
    key = os.environ.get(F["key_env"], "")
    if not key:
        sys.exit(f"set {F['key_env']} first (a free Finnhub key, as a user environment variable); nothing fetched")
    return _talk_get(F["base"], params_extra={"token": key}), F          # the key stays in the request only, never printed or stored


def cmd_talk_probe(cfg, a):
    """One call per Finnhub endpoint: does the free key allow company news and recommendation trends? Prints HTTP status only."""
    from crowd_data import talk_sources as TS
    need(cfg, "driver_lab.talk_sources.enabled")
    get, F = _finnhub_get(cfg)
    out = TS.probe(get, TS.Limiter(F["per_minute"]))
    for k, v in out.items():
        print(f"PROBE {k}: HTTP {v['http']} rows {v['rows']} -> {'FREE, usable' if v['free'] else 'NOT available on this key (row stays RED)'}")
    root = data_root(cfg)
    (root / "reports").mkdir(exist_ok=True)
    import json
    (root / "reports" / "talk_probe.json").write_text(json.dumps({"made": calgary(), "probe": out}))


def cmd_talk_fetch(cfg, a):
    """Finnhub headlines (~1y) + analyst recommendation trends for the AI tickers, inside 30 calls a minute. Resumable: skips tickers already cached today."""
    from crowd_data import talk_sources as TS, corpus as CORPUS, league_blind as LB_
    need(cfg, "driver_lab.talk_sources.enabled")
    get, F = _finnhub_get(cfg)
    lim = TS.Limiter(F["per_minute"])
    root = data_root(cfg)
    end = pd.Timestamp(calgary()[:10]).normalize()
    start = end - pd.Timedelta(days=F["history_days"])
    tickers = a.tickers or sorted(set(CORPUS.ai_race_tickers(cfg)) | (set(LB_.frozen_universe(cfg)["ticker"]) if (cfg.get("league") or {}).get("universe_ai") else set()))   # the frozen AI-only list too (TSM, ASML, ARM ...)
    added = errors = 0
    for t in tickers:
        try:
            if getattr(a, "walk", False):                  # busy names and names never walked: windowed, so a capped reply cannot hide the older months
                n_, c_ = TS.finnhub_news_walk(root, t, str(start.date()), str(end.date()), get, lim, int(F["walk"]["window_days"]), int(F["walk"]["cap_rows"]))
                added += n_
                print(f"  {t}: walked, {n_} new headlines in {c_} calls")
            else:
                added += TS.finnhub_news(root, t, str(start.date()), str(end.date()), get, lim)
            TS.finnhub_reco(root, t, get, lim)
        except Exception as e:                      # one ticker failing never stops the rest; the error is printed once per ticker
            errors += 1
            print(f"  {t}: {e}")
    print(f"{len(tickers)} tickers, {added} new headlines, {errors} errors (about {len(tickers) * 2 / F['per_minute']:.0f} minutes at {F['per_minute']}/min)")


def cmd_talk_daily(cfg, a):
    """Forward-only ApeWisdom snapshot (one pull a day, our tickers only)."""
    from crowd_data import talk_sources as TS, corpus as CORPUS
    need(cfg, "driver_lab.talk_sources.enabled")
    A = cfg["driver_lab"]["talk_sources"]["apewisdom"]
    n = TS.apewisdom_snapshot(data_root(cfg), set(CORPUS.ai_race_tickers(cfg)), _talk_get(A["base"]), TS.Limiter(A["per_minute"]), calgary()[:10], A["pages"])
    print(f"apewisdom: {n} rows saved" if n else "apewisdom: today's snapshot already saved")


def cmd_universe_audit(cfg, a):
    """SEC check of every shown ticker (exchange, name, CIK from one file) plus the first filing dates of the new names (IPO anchors). ~6 SEC calls."""
    from crowd_data import universe as UNI
    need(cfg, "driver_lab.universe.enabled")
    get_json, _ = sec_filings.http_pair(cfg)
    out = UNI.audit_sec(cfg, get_json, sorted(UNI.shown(cfg)), calgary())
    root = data_root(cfg)
    (root / "reports").mkdir(exist_ok=True)
    import json
    (root / UNI.settings(cfg)["audit_report"]).write_text(json.dumps(out, default=str))
    miss = [t for t, v in out["tickers"].items() if not v["in_sec_list"]]
    print(f"audited {len(out['tickers'])} tickers; not in the SEC list: {', '.join(miss) or 'none'}")
    for t, v in out["new_names"].items():
        print(f"  {t}: {v}")


def cmd_shares_fetch(cfg, a):
    """SEC cover-page share counts (one small file per ticker, cached, 5 calls a second) for company size."""
    from crowd_data import magnitude as MG, corpus as CORPUS
    need(cfg, "driver_lab.magnitude.enabled")
    get_json, _ = sec_filings.http_pair(cfg)
    base = "https://data.sec.gov"
    ciks = sec_filings.cik_map(get_json(cfg["filings"]["tickers_url"]))
    tickers = a.tickers or CORPUS.ai_race_tickers(cfg)
    got, miss = MG.fetch_shares(data_root(cfg), tickers, ciks, get_json, base)
    print(f"{got} share-count files fetched, {len(miss)} missing" + ("".join(f"\n  {m}" for m in miss)))


def cmd_relations(cfg, a):
    need(cfg, "driver_lab.relations.enabled")
    _, gt = sec_filings.http_pair(cfg)
    t0 = time.monotonic()
    out = RL.run(cfg, data_root(cfg), gt, a.tickers or DR.settings(cfg)["tickers"])
    print(f"done in {time.monotonic() - t0:.0f}s: {out['links']} links stored")


def cmd_policy(cfg, a):
    need(cfg, "driver_lab.policy.enabled")
    import requests

    def get_json(url, params=None):
        r = requests.get(url, params=params, headers={"User-Agent": "Ledger research (personal, non-commercial)"},
                         timeout=60)
        r.raise_for_status()
        return r.json()
    t0 = time.monotonic()
    out = PO.run(cfg, data_root(cfg), get_json)
    print(f"done in {time.monotonic() - t0:.0f}s: {out['documents']} documents, {out['signed']} with a clear sign")


def _universe(cfg) -> list[str]:
    C = DR.settings(cfg)
    return sorted(set(C["tickers"]) | set(MR.settings(cfg)["benchmark"]))


def cmd_news_fetch(cfg, a):
    need(cfg, "driver_lab.news_ai.enabled")
    import os
    import requests
    av = cfg["alphavantage"]
    key = os.environ.get(av["key_env"], "")
    if not key:
        sys.exit(f"set {av['key_env']} first (the site's Alpha Vantage key); nothing fetched")

    def get(params):
        return requests.get(av["api"], params={**params, "apikey": key}, timeout=60).json()
    out = NA.fetch(cfg, data_root(cfg), get, a.tickers or DR.settings(cfg)["tickers"])
    print(f"{out['calls']} calls, {out['added']} headlines" + ("" if out["finished"] else " (not finished: rerun later)"))


def cmd_news_tag(cfg, a):
    need(cfg, "driver_lab.news_ai.enabled")
    t0 = time.monotonic()
    out = NA.tag(cfg, data_root(cfg), NA.make_call(cfg, _universe(cfg)), a.tickers or DR.settings(cfg)["tickers"], a.limit)
    n = sum(v.get("tagged", 0) for v in out.values())
    secs = time.monotonic() - t0
    print(f"done in {secs:.0f}s: {n} headlines tagged" + (f" ({secs / n:.1f}s each)" if n else ""))


def cmd_news_check(cfg, a):
    need(cfg, "driver_lab.news_ai.enabled")
    root = data_root(cfg)
    p = root / "reports" / "news_check.csv"
    if p.exists():
        print(NA.agreement(pd.read_csv(p).fillna("")), "(need", NA.settings(cfg)["min_agreement"], ")")
        return
    parts = []
    for t in DR.settings(cfg)["tickers"]:
        tg, nw = NA.read_tags(root, t), NA.read_news(root, t)
        if tg is not None and nw is not None and len(tg):
            parts.append((tg, nw))
    if not parts:
        sys.exit("no tagged headlines yet (run news-fetch and news-tag)")
    tg = pd.concat([x for x, _ in parts], ignore_index=True)
    nw = pd.concat([y for _, y in parts], ignore_index=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    NA.check_sample(tg, nw, NA.settings(cfg)["check_sample"]).to_csv(p, index=False)
    print(f"wrote {p}: fill human_type / human_direction, then run news-check again")


def cmd_dip_test(cfg, a):
    from crowd_data.tickers import build_ticker_table
    S = DT.settings(cfg)
    names = DT.universe(cfg, build_ticker_table(cfg)[0])
    if a.list:
        print(f"E2 universe ({len(names)} names before data checks):", " ".join(names))
        print("PowerShell, one per line:")
        print("python crowd-data\\fetch.py stocks --tickers " + " ".join(names + ["SPY", "SMH", "QQQ"]))
        print("python crowd-data\\fetch_filings.py --tickers " + " ".join(names))
        print("python crowd-data\\driver_lab.py text --tickers " + " ".join(names))
        return
    need(cfg, "driver_lab.dip_test.enabled")
    root = data_root(cfg)
    store, rep = root / "store", root / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    log_p = rep / "edge_trial_log.csv"
    if log_p.exists() and not a.open_holdout:
        done = pd.read_csv(log_p)
        if (done.get("family", pd.Series(dtype=str)).astype(str).str.startswith("E2")).any():
            sys.exit("E2 has already been run once (reports/edge_trial_log.csv). The entry says ONCE: not re-running.")
    lo, hi = (S["holdout"] if a.open_holdout else (S["start"], S["end"]))

    def close(t):
        p = store / "stocks" / f"{t}.parquet"
        if not p.exists():
            return None
        s = pd.read_parquet(p)
        return pd.Series(s["adj_close"].astype("float64").values, index=pd.to_datetime(s["date"])).sort_index()
    bench = {k: close(k) for k in ("SPY", "SMH", "QQQ")}
    if bench["SPY"] is None:
        sys.exit("SPY prices missing from the store")
    bench = {k: v for k, v in bench.items() if v is not None}
    used, dropped, px_by, ev_by = [], [], {}, {}
    for t in names:
        px = close(t)
        txt = FT.read_text_scores(root, t)
        fil = read_filings(root, t)
        if px is None:
            dropped.append(f"{t}: no stock prices"); continue  # noqa: E702
        px = px[(px.index >= pd.Timestamp(lo) - pd.Timedelta(days=40)) & (px.index <= pd.Timestamp(hi) + pd.Timedelta(days=40))]
        if not a.open_holdout and (px.index.max() - px.index.min()).days < 365 * S["min_years"]:
            dropped.append(f"{t}: under {S['min_years']} years of prices"); continue  # noqa: E702
        if fil is None or not fil["form"].astype(str).str.upper().isin(["8-K", "8-K/A"]).any():
            dropped.append(f"{t}: no 8-K filings (foreign filer or not fetched)"); continue  # noqa: E702
        if txt is None or not (txt["rules_id"] == S["rules_id"]).any():
            dropped.append(f"{t}: 8-Ks not scored with rules {S['rules_id']} (run driver_lab.py text)"); continue  # noqa: E702
        d0 = [i for i in DT.events(txt, px.index, cfg) if pd.Timestamp(lo) <= px.index[i] <= pd.Timestamp(hi)]
        used.append(t)
        px_by[t], ev_by[t] = px, d0
    eff, rho = DT.effective_names(px_by, bench["SPY"])
    lines = [f"# E2: bad-news 8-K dip, then recovery? ({'HOLDOUT' if a.open_holdout else 'test years'})", "",
             f"Run {calgary()} (Calgary). PREREGISTRATION.md entry E2 (2026-12-10), rules_id {S['rules_id']}. "
             f"Period {lo}..{hi}. Paper research only, not financial advice. Shares, stock minus SPY minus "
             f"{S['cost_round_trip_pct']}% cost. Survivor-selected universe (today's lists).",
             f"Names used {len(used)} of {len(names)}; average pairwise correlation {rho:.2f}; effective names {eff:.1f}.", ""]
    rows = []
    for H in S["horizons"]:
        tr = pd.concat([DT.trades(t, px_by[t], bench, ev_by[t], H, cfg) for t in used], ignore_index=True) \
            if used else pd.DataFrame()
        trials = DT.count_trials(cfg, root) + (0 if a.open_holdout else len(S["horizons"]))
        counts = tr.groupby("ticker").size().to_dict() if len(tr) else {}
        plac = DT.placebo(px_by, bench, counts, H, cfg, S["placebo_runs"], S["seed"] + H) if counts else np.array([])
        r = DT.evaluate(tr, cfg, trials, plac, eff)
        rows.append({"family": f"E2-{H}", "H": H, **{k: v for k, v in r.items() if k not in ("years", "fails")},
                     "years": r.get("years"), "fails": "; ".join(r.get("fails", []))})
        if len(tr):
            tr.to_csv(rep / f"e2_trades_H{H}{'_holdout' if a.open_holdout else ''}.csv", index=False)
    cols = ["family", "n", "names", "mean_net_pct", "t_month", "ci95", "independent_bets", "mde_pct", "placebo_pct",
            "years_positive", "mean_wo_top5", "dsr", "alpha_pct", "alpha_t", "bull_run_artifact", "trials_counted",
            "verdict"]
    lines += [md_table(rows, cols), "", "Per year (mean net %):"]
    lines += [f"- {r['family']}: {r.get('years')}" for r in rows]
    lines += ["", "Why not a candidate:"] + [f"- {r['family']}: {r['fails'] or 'passes every check'}" for r in rows]
    lines += ["", "Dropped names:"] + ([f"- {d}" for d in dropped] or ["- none"])
    (rep / f"e2_report{'_holdout' if a.open_holdout else ''}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not a.open_holdout:
        new = pd.DataFrame([{"date": calgary(), "family": r["family"], "horizon": r["H"], "universe": f"E2 {len(used)} names",
                             "settings": S["rules_id"], "verdict": r["verdict"]} for r in rows])
        new.to_csv(log_p, mode="a", header=not log_p.exists(), index=False)
    print("\n".join(lines))


def _rets(store: Path, t: str) -> pd.Series | None:
    p = store / "stocks" / f"{t}.parquet"
    if not p.exists():
        return None
    s = pd.read_parquet(p)
    return pd.Series(s["adj_close"].astype("float64").pct_change().values * 100, index=pd.to_datetime(s["date"]))


def relations_line(root) -> str:
    rel = RL.read_relations(root)
    if rel is None or rel.empty:
        return "no relations.parquet (run driver_lab.py relations)."
    r = rel.dropna(subset=["mentioned"]).sort_values("filed").groupby(["filer", "mentioned"]).tail(1)
    return "; ".join(f"{x.filer}->{x.mentioned} {x.relation} ({x.mentions}x, 10-K {pd.Timestamp(x.filed).date()}"
                     + (f", {x.share_pct:g}% of revenue" if pd.notna(x.share_pct) else "") + ")"
                     for x in r.itertuples()) + "."


def news_agreement(root) -> dict | str:
    p = root / "reports" / "news_check.csv"
    return NA.agreement(pd.read_csv(p).fillna("")) if p.exists() else "not done yet"


def cmd_tag(cfg, a):
    need(cfg, "driver_lab.classifier.enabled")
    t_all = time.monotonic()
    C, M, R, F = DR.settings(cfg), MR.settings(cfg), reg_settings(cfg), ED.freeze_settings(cfg)
    root = data_root(cfg)
    store = root / "store"
    macro = load_macro(cfg)
    bench = _rets(store, C["benchmark"])
    smh = _rets(store, "SMH")
    loaded, gaps, text_cov, fallback_added = {}, [], [], {}
    N = NA.settings(cfg)
    NA_on, ai_events = bool(N.get("enabled")), {}
    P = (cfg["driver_lab"].get("policy") or {})
    pol = PO.read_policy(root) if P.get("use_in_tags") else None
    if P.get("use_in_tags") and pol is None:
        gaps.append("policy dial on but no policy_events.parquet: run driver_lab.py policy")
    for t in C["tickers"]:
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            gaps.append(f"{t}: no stock prices in the store")
            continue
        stock = pd.read_parquet(sp)
        ep = store / "earnings" / f"{t}.parquet"
        earn = pd.read_parquet(ep) if ep.exists() else None
        fil = read_filings(root, t)
        txt = FT.read_text_scores(root, t)
        n_before = 0 if earn is None else len(earn)
        earn = earnings_from_8k(fil, earn, cfg)
        fallback_added[t] = (0 if earn is None else len(earn)) - n_before
        day = MR.daily_frame(stock, cfg)
        day["abn"] = day["ret"] - (day["date"].map(bench) if bench is not None and t != C["benchmark"] else 0.0)
        closes = pd.Series(pd.to_numeric(stock["close"], errors="coerce").values, index=pd.to_datetime(stock["date"]))
        opt = MR.option_frame(read_options(store, t, cfg), closes, cfg)
        ev = ED.events(day["date"], earn, macro, fil, cfg, text=txt)
        if pol is not None:
            ev = pd.concat([x for x in [ev, PO.events_for(t, day["date"], pol, cfg)] if len(x)], ignore_index=True).sort_values("i")
        if (cfg["driver_lab"].get("world_events") or {}).get("use_in_tags"):
            ev = pd.concat([x for x in [ev, PO.world_events_for(t, day["date"], cfg)] if len(x)], ignore_index=True).sort_values("i")
        if NA_on:
            aiev = NA.events(NA.read_tags(root, t), day["date"], cfg)
            ai_events[t] = aiev
            if N.get("use_in_tags") and len(aiev):
                ev = pd.concat([x for x in [ev, aiev.drop(columns=["direction"])] if len(x)], ignore_index=True).sort_values("i")
        ev = ev[(ev["date"] >= M["start"]) & (ev["date"] <= M["end"])].reset_index(drop=True)
        tight = tag(day["date"], earn, macro, fil, cfg, macro_window=tuple(R["tight_macro_window"]))
        q = day.merge(tight, on="date")
        q = q[(q["regime"] == "QUIET") & (q["date"] >= M["start"]) & (q["date"] <= M["end"])]
        base = float(q["abn"].abs().mean()) if len(q) else np.nan
        loaded[t] = {"day": day, "opt": opt, "ev": ev, "base": base, "asof": str(day["date"].max().date())}
        want = len(FT.wanted(fil, cfg)) if fil is not None and "accession" in fil else None
        text_cov.append({"ticker": t, "8k_to_score": want, "scored": 0 if txt is None else len(txt),
                         "with_hits": 0 if txt is None else int(txt["severity"].notna().sum()),
                         "oldest_filing": None if fil is None or fil.empty else str(pd.to_datetime(fil["filed"]).min().date())})
        warn = (cfg.get("filings") or {}).get("history_warn_after")
        if fil is not None and len(fil) and warn and str(pd.to_datetime(fil["filed"]).min().date()) > warn:
            gaps.append(f"{t}: SEC filings only from {pd.to_datetime(fil['filed']).min().date()} (8-K events missing "
                        "before that; check filings.predecessor_ciks and re-run fetch_filings.py)")
        if fil is None:
            gaps.append(f"{t}: no SEC filings in the store")
        elif "accession" not in fil:
            gaps.append(f"{t}: filings have no accession numbers (re-run fetch_filings.py)")
        if earn is None or earn.empty:
            gaps.append(f"{t}: no earnings dates")
        else:
            gaps += [f"{t}: {g}" for g in MR.earnings_gaps(earn, M["start"], M["end"])]

    # windows: frozen from early years (dial) or measured on the whole period (description only)
    frozen_note, report_start = "", pd.Timestamp(M["start"])
    if F.get("enabled"):
        path = store / F["file"]
        windows = ED.load_frozen(path)
        if windows is None or a.refreeze:
            paths = []
            for t, L in loaded.items():
                e = L["ev"][(L["ev"]["date"] >= F["measure_start"]) & (L["ev"]["date"] <= F["measure_end"])]
                paths.append(ED.paths(t, L["day"].assign(iv_atm=np.nan), e, L["base"], cfg))
            allp = pd.concat([p for p in paths if len(p)], ignore_index=True) if any(len(p) for p in paths) else pd.DataFrame()
            summ, curve = ED.summarize(allp, cfg)
            windows = ED.measured_windows(summ, curve, cfg) if len(summ) else {}
            print(ED.save_frozen(path, ED.frozen_record(windows, summ, cfg, calgary()), a.refreeze))
            windows = ED.load_frozen(path)
        import json
        rec = json.loads(path.read_text(encoding="utf-8"))
        frozen_note = (f"Windows FROZEN on {rec['measured_on'][0]}..{rec['measured_on'][1]} (saved {rec['as_of']}, "
                       f"store/{F['file']}); results below cover only dates after {rec['measured_on'][1]}.")
        report_start = pd.Timestamp(rec["measured_on"][1]) + pd.Timedelta(days=1)
    else:
        paths = [ED.paths(t, L["day"].assign(iv_atm=np.nan), L["ev"], L["base"], cfg) for t, L in loaded.items()]
        allp = pd.concat([p for p in paths if len(p)], ignore_index=True) if any(len(p) for p in paths) else pd.DataFrame()
        summ, curve = ED.summarize(allp, cfg)
        windows = ED.measured_windows(summ, curve, cfg) if len(summ) else {}
        frozen_note = ("Windows measured on the SAME history they describe (freeze dial off): a description, "
                       "not a test.")

    # spillover (dial)
    S = C.get("spillover") or {}
    pairs, spill = pd.DataFrame(), pd.DataFrame()
    if S.get("enabled"):
        rets = {t: L["day"].set_index("date")["ret"] for t, L in loaded.items()}
        RLs = cfg["driver_lab"].get("relations") or {}
        rel = RL.read_relations(root) if RLs.get("use_in_spillover") else None
        pairs = DR.spillover({t: L["ev"] for t, L in loaded.items()}, rets, cfg, rel)
        for t, L in loaded.items():
            se = DR.spill_events(pairs, t, L["day"]["date"])
            if len(se):
                L["ev"] = pd.concat([L["ev"], se], ignore_index=True).sort_values("i").reset_index(drop=True)
        absx = {t: (L["day"].set_index("date")["abn"].abs() / L["base"]) for t, L in loaded.items()}
        spill = DR.spill_effect(pairs, absx, by_link=rel is not None)

    impact = pd.DataFrame()
    if ai_events:
        mv = []
        for t, aiev in ai_events.items():
            L = loaded.get(t)
            if L is None or not len(aiev) or not L["base"] > 0:
                continue
            abn = L["day"]["abn"].to_numpy(dtype="float64")
            ok = aiev[(aiev["date"] >= report_start) & (aiev["date"] <= pd.Timestamp(M["end"]))]
            mv.append(pd.DataFrame({"type": ok["type"], "direction": ok["direction"],
                                    "m0": [abn[i] / L["base"] for i in ok["i"]]}).dropna())
        impact = NA.impact_table(pd.concat(mv, ignore_index=True)) if mv else pd.DataFrame()

    out_dir = store / "driver_lab" / "tags"
    out_dir.mkdir(parents=True, exist_ok=True)
    split_rows, drv_rows, unexpl = [], [], []
    end = pd.Timestamp(M["end"])
    for t, L in loaded.items():
        tags, _ = DR.classify(L["day"], L["ev"], windows, cfg)
        tags.insert(0, "ticker", t)
        tags.to_parquet(out_dir / f"{t}.parquet", index=False)
        rp = tags[(tags["date"] >= report_start) & (tags["date"] <= end)]
        split_rows += MR.ticker_table(t, "ai_core" if t in M["ai_core"] else "control", L["day"],
                                      rp[["date", "regime"]], L["opt"], smh, cfg)[0]
        n = max(len(rp), 1)
        drv_rows.append({"ticker": t, "days": len(rp), "pct_event": round((rp["regime"] == "EVENT").mean() * 100, 1),
                         **{d: round((rp["drivers"].str.split(";").apply(lambda x, d=d: d in x)).sum() / n * 100, 1)
                            for d in ["D1", "D3", "D4", "D5", "D6", "E1", "NEWS", "SPILL", "POLICY", "WORLD"]},
                         **{f"scope_{s}": round((rp["scopes"].str.split(";").apply(lambda x, s=s: s in x)).sum() / n * 100, 1)
                            for s in ["WORLD", "SECTOR", "COMPANY"]},
                         "unexplained": int(rp["unexplained"].sum())})
        big = rp[rp["unexplained"]].nlargest(5, "move_x")
        unexpl += [f"{t} {r.date.date()} {r.move_x:.1f}x normal" for r in big.itertuples()]
    secs = time.monotonic() - t_all
    period = f"{report_start.date()}..{end.date()}"
    lines = [
        "# Driver tags (Part 7 step 1): what was driving each ticker-day",
        "",
        f"Generated {calgary()} (Calgary). Data as of: " + ", ".join(f"{t} {L['asof']}" for t, L in loaded.items()) + ".",
        "Descriptive only: no pass/fail, no trading rule, no model, not a trial. Not financial advice, research only.",
        "",
        f"Period shown: {period}. {frozen_note}",
        "Windows (trading days around Day 0; unscheduled events never tag a day before they were public): "
        + ", ".join(f"{k} {a_:+d}..{b:+d}" for k, (a_, b) in sorted(windows.items())),
        "",
        "## Share of days carrying each driver (%)",
        "D1 earnings, D3 macro, D4 fear/person/probe, D5 deal, D6 catalyst, E1 late filing, NEWS = company news not "
        "yet classified, SPILL = spillover from a related pillar name, POLICY = US government document (step 1b), WORLD = hand-picked sourced shock day (calendars/world_events.csv). Scope: WORLD / SECTOR / COMPANY. A day can carry "
        "several. unexplained = QUIET day moving more than "
        f"{C['big_move_x']}x the ticker's normal day.",
        md_table(drv_rows, ["ticker", "days", "pct_event", "D1", "D3", "D4", "D5", "D6", "E1", "NEWS", "SPILL", "POLICY", "WORLD",
                            "scope_WORLD", "scope_SECTOR", "scope_COMPANY", "unexplained"]),
        "",
        "## QUIET vs EVENT with these tags",
        md_table(split_rows, ["ticker", "group", "regime", "days", "pct_days", "avg_abs_move", "avg_abs_10d",
                              "corr_smh", "iv_minus_rv", "spread_pct"]),
        "",
        "## Spillover: do related names move when a pillar has its own event?",
        ("Dial off." if not S.get("enabled") else
         f"Related = daily-move correlation with the pillar >= {S['min_corr']} over the {S['corr_days']} sessions "
         "BEFORE Day 0. day0_x_normal = the other name's |move vs SPY| on Day 0, in its own normal-day units. "
         "Compare related (True) with unrelated (False) names on the same days."),
        md_table(spill.to_dict("records") if len(spill) else [],
                 ["pillar", "type", "related"] + (["link"] if "link" in spill else []) + ["n", "avg_corr", "day0_x_normal"]),
        "",
        "10-K links (who names whom, dated by the filing; dial driver_lab.relations.use_in_spillover): "
        + (relations_line(root) if (cfg["driver_lab"].get("relations") or {}).get("use_in_spillover") else "off.")
        + " Moat / government stance are human-judgment notes (context_notes table), not model inputs.",
        "",
        "## AI news: measured impact by type and direction (no cap)",
        ("AI news dial off." if not NA_on else
         f"Tagged by {N['model']} (confidence >= {N['min_confidence']}); the AI says what and which way, the size is "
         "measured: median |Day-0 move vs SPY| in x-normal-day units. share_same_way = how often the stock moved the "
         "way the headline pointed. Day 0 = first open after publication. Hand-check agreement: "
         + str(news_agreement(root)) + f" (need {N['min_agreement']}); used in the tags above: "
         + ("yes" if N.get("use_in_tags") else "no") + "."),
        md_table(impact.to_dict("records") if len(impact) else [],
                 ["type", "direction", "n", "median_abs_x", "mean_signed_x", "share_same_way"]),
        "",
        "## Filing text coverage (keyword severity)",
        f"use_severity dial: {'on' if (cfg['driver_lab'].get('filing_text') or {}).get('use_severity') else 'off'}. "
        "Only keyword hits are stored, never the text. No hit = severity unknown (null).",
        md_table(text_cov, ["ticker", "8k_to_score", "scored", "with_hits", "oldest_filing"]),
        "",
        "Earnings dates added from 8-K Item 2.02 (dial driver_lab.earnings_fallback): "
        + ", ".join(f"{t} {n}" for t, n in fallback_added.items()),
        "",
        "## Biggest UNEXPLAINED days (check these are not missed events)",
        *([f"- {u}" for u in unexpl] or ["- none"]),
        "",
        "## Data gaps",
        *([f"- {g}" for g in gaps] or ["- none found"]),
        "",
        f"Run time {secs:.0f}s for {len(loaded)} tickers. Tags: store/driver_lab/tags/<TICKER>.parquet "
        "(date, regime, drivers, scopes, reasons, evidence, move_x, unexplained).",
    ]
    rep = root / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    (rep / "driver_tags.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {rep / 'driver_tags.md'} ({secs:.0f}s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("text")
    p.add_argument("--tickers", nargs="*")
    p.add_argument("--limit", type=int, help="at most this many filings per ticker (pilot)")
    p.add_argument("--rescore", action="store_true", help="re-score from cached text only (no SEC requests)")
    p = sub.add_parser("text-check")
    p.add_argument("--tickers", nargs="*")
    p.add_argument("--n", type=int, default=15, help="random filings per bucket")
    p.add_argument("--buckets", nargs="*", type=int, default=[-3, -2], help="severity buckets to sample")
    p = sub.add_parser("filing-ai")
    p.add_argument("--tickers", nargs="*")
    p.add_argument("--limit", type=int, help="at most this many filings per ticker (pilot)")
    p.add_argument("--gold", action="store_true", help="only the hand-checked filings (the exam)")
    p.add_argument("--gold-file", help="another exam CSV (e.g. reports/fresh_gold.csv)")
    p.add_argument("--model", help="override driver_lab.filing_ai.model for a side-by-side exam")
    p.add_argument("--start", help="only filings on/after this date (YYYY-MM-DD)")
    p.add_argument("--end", help="only filings on/before this date")
    p.add_argument("--confirm", action="store_true", help="really call the API (without it: dry run, prints the plan)")
    p.add_argument("--reason", help="why a re-read is needed (required when it re-reads filings labelled under an older version)")
    p = sub.add_parser("pilot")
    p = sub.add_parser("filing-ai-check")
    p.add_argument("--gold-file", help="another exam CSV (e.g. reports/fresh_gold.csv)")
    p.add_argument("--model", help="score the labels of this model")
    p = sub.add_parser("filing-ai-sheet")
    p.add_argument("--tickers", nargs="*")
    p.add_argument("--n", type=int, default=60)
    p.add_argument("--seed", type=int, default=20261211, help="a new seed = a new exam (an exam once seen is spent)")
    p.add_argument("--neg-share", type=float, default=0.5, help="share drawn from filings with a negative keyword hit")
    p.add_argument("--shock-share", type=float, default=0.0,
                   help="share drawn from filings followed by a big down move (chooses rows only; labels stay text-only)")
    p.add_argument("--shock-min-x", type=float, default=-2.0, help="big down move = excess vs SPY <= this x normal")
    p.add_argument("--exclude", nargs="*", help="earlier exam CSVs (ticker, filed): those filing days are skipped")
    p.add_argument("--out", default="fresh_gold", help="sheet name under reports/ (never overwritten)")
    p.add_argument("--holdout", action="store_true", help="draw ONLY from the locked AI-race holdout (final test)")
    p.add_argument("--ai-race", action="store_true", help="tickers = driver_lab.ai_race.tickers")
    p = sub.add_parser("filing-ai-requote")
    p.add_argument("--gold-file", required=True)
    p.add_argument("--prompt-id", help="label version to re-check (default: the current config's)")
    p.add_argument("--mode", default="ordered")
    p = sub.add_parser("corpus-check")
    p.add_argument("--fix", action="store_true", help="remove corrupt / empty cache files + exact duplicate rows only")
    p = sub.add_parser("corpus-labels")
    p.add_argument("--files", nargs="*", help="exam sheet CSVs (default: reports/*_gold.csv)")
    p.add_argument("--labeller", default="claude_hand", help="who labelled these sheets (e.g. emci)")
    p.add_argument("--prompts", nargs="*", help="AI prompt ids to compare (default: the current one)")
    p = sub.add_parser("spill-days")
    p.add_argument("--source", required=True)
    p.add_argument("--days", nargs="+", required=True, help="YYYY-MM-DD event days")
    p.add_argument("--tickers", nargs="+", required=True)
    p.add_argument("--bench", default="SPY")
    sub.add_parser("tables")
    sub.add_parser("reader-feed")
    sub.add_parser("talk-probe")
    sub.add_parser("talk-daily")
    sub.add_parser("universe-audit")
    p = sub.add_parser("shares-fetch")
    p.add_argument("--tickers", nargs="*")
    p = sub.add_parser("talk-fetch")
    p.add_argument("--walk", action="store_true", help="walk the year in windows (split when a reply hits the cap) instead of one reply")
    p.add_argument("--tickers", nargs="*")
    sub.add_parser("inventory")
    sub.add_parser("event-objects")
    p = sub.add_parser("daily-list")
    p.add_argument("--tickers", nargs="*")
    p = sub.add_parser("daily-ai")
    p.add_argument("--tickers", nargs="*")
    p.add_argument("--reason")
    p.add_argument("--confirm", action="store_true")
    p = sub.add_parser("relations")
    p.add_argument("--tickers", nargs="*")
    sub.add_parser("policy")
    p = sub.add_parser("news-fetch")
    p.add_argument("--tickers", nargs="*")
    p = sub.add_parser("news-tag")
    p.add_argument("--tickers", nargs="*")
    p.add_argument("--limit", type=int, help="at most this many headlines per ticker (pilot)")
    sub.add_parser("news-check")
    p = sub.add_parser("dip-test")
    p.add_argument("--list", action="store_true", help="print the E2 universe and the fetch commands")
    p.add_argument("--open-holdout", action="store_true", help="read the locked holdout year (once, after the bar is met)")
    p = sub.add_parser("tag")
    p.add_argument("--refreeze", action="store_true", help="re-measure the frozen windows (old file kept)")
    args = ap.parse_args()
    cfg = load_config()
    {"text": cmd_text, "text-check": cmd_text_check, "filing-ai": cmd_filing_ai, "filing-ai-check": cmd_filing_ai_check, "spill-days": cmd_spill_days, "filing-ai-sheet": cmd_filing_ai_sheet, "pilot": cmd_pilot, "corpus-check": cmd_corpus_check, "filing-ai-requote": cmd_filing_ai_requote, "corpus-labels": cmd_corpus_labels, "tables": cmd_tables, "reader-feed": cmd_reader_feed, "talk-probe": cmd_talk_probe, "talk-fetch": cmd_talk_fetch, "talk-daily": cmd_talk_daily, "shares-fetch": cmd_shares_fetch, "universe-audit": cmd_universe_audit, "inventory": cmd_inventory, "event-objects": cmd_event_objects, "daily-list": cmd_daily_list, "daily-ai": cmd_daily_ai, "relations": cmd_relations, "policy": cmd_policy,
     "dip-test": cmd_dip_test, "news-fetch": cmd_news_fetch, "news-tag": cmd_news_tag, "news-check": cmd_news_check,
     "tag": cmd_tag}[args.cmd](cfg, args)
