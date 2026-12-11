"""Step 0 mini test, QUIET vs EVENT ("What's driving it"). Descriptive only: no pass/fail, no trading rule, no model,
not a trial. Reads the existing store; prints what is missing instead of guessing.

    python crowd-data/mini_regime_test.py          (needs driver_lab.mini_test.enabled: true in config.local.yaml)

Writes <data_root>/reports/mini_regime_test.md and reports/mini_regime/<TICKER>.svg (price, EVENT days shaded).
"""
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from crowd_data import event_decay as ED, filing_text as FT, mini_regime as MR  # noqa: E402
from crowd_data.clean_options import read_options  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.regimes import earnings_from_8k, load_macro, settings as reg_settings, tag  # noqa: E402
from crowd_data.sources.sec_filings import read_filings  # noqa: E402


def calgary_now() -> str:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Edmonton")).strftime("%Y-%m-%d %H:%M %Z")
    except Exception:  # noqa: BLE001 - no tz database: say so instead of guessing an offset
        return datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC (no tz database; pip install tzdata)")


def md_table(rows: list[dict], cols: list[str]) -> str:
    def f(v):
        return "n/a" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
    return "\n".join(["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
                     + ["| " + " | ".join(f(r.get(c)) for c in cols) + " |" for r in rows])


if __name__ == "__main__":
    cfg = load_config()
    M = MR.settings(cfg)
    if not M.get("enabled"):
        sys.exit("Dial driver_lab.mini_test.enabled is off: set it true in crowd-data/config.local.yaml.")
    root = data_root(cfg)
    store, out_dir = root / "store", root / "reports"
    chart_dir = out_dir / "mini_regime"
    chart_dir.mkdir(parents=True, exist_ok=True)
    macro = load_macro(cfg)
    R = reg_settings(cfg)
    names = [(t, "ai_core") for t in M["ai_core"]] + [(t, "control") for t in M["control"]] + \
            [(t, "benchmark") for t in M["benchmark"]]
    t_all = time.monotonic()
    smh_path = store / "stocks" / "SMH.parquet"
    smh_ret = None
    if smh_path.exists():
        s = pd.read_parquet(smh_path)
        smh_ret = pd.Series(s["adj_close"].astype("float64").pct_change().values * 100, index=pd.to_datetime(s["date"]))
    spy_path = store / "stocks" / "SPY.parquet"
    spy_ret = None
    if spy_path.exists():
        s = pd.read_parquet(spy_path)
        spy_ret = pd.Series(s["adj_close"].astype("float64").pct_change().values * 100, index=pd.to_datetime(s["date"]))
    spec_rows, tight_rows, gaps, unexplained, per_ticker_sec, asof = [], [], [], [], [], {}
    decay_paths, decay_moves, kept = [], [], {}
    for t, group in names:
        t0 = time.monotonic()
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            gaps.append(f"{t}: no stock prices in the store (download needed)")
            print(f"{t}: no stock prices, skipped")
            continue
        stock = pd.read_parquet(sp)
        ep = store / "earnings" / f"{t}.parquet"
        earn = pd.read_parquet(ep) if ep.exists() and group != "benchmark" else None
        fil = read_filings(root, t) if group != "benchmark" else None
        if group != "benchmark":
            earn = earnings_from_8k(fil, earn, cfg)          # dial driver_lab.earnings_fallback (default off)
        opts = read_options(store, t, cfg)
        day = MR.daily_frame(stock, cfg)
        closes = pd.Series(pd.to_numeric(stock["close"], errors="coerce").values, index=pd.to_datetime(stock["date"]))
        opt = MR.option_frame(opts, closes, cfg)
        asof[t] = {"stock": str(day["date"].max().date()),
                   "options": str(pd.to_datetime(opts["date"]).max().date()) if len(opts) else "none"}
        if group != "benchmark":
            if earn is None:
                gaps.append(f"{t}: no earnings dates in the store")
            else:
                gaps += [f"{t}: {g}" for g in MR.earnings_gaps(earn, M["start"], M["end"])]
            if fil is None:
                gaps.append(f"{t}: no SEC filings in the store (8-K events not tagged; run fetch_filings.py)")
            elif "items" not in fil or fil["items"].isna().all():
                gaps.append(f"{t}: filings have no 8-K item codes (re-run fetch_filings.py); proxy rule used")
        if opts.empty:
            gaps.append(f"{t}: no options data (IV and spread columns n/a)")
        tags = tag(day["date"], earn, macro, fil, cfg)
        tight = tag(day["date"], earn, macro, fil, cfg, macro_window=tuple(R["tight_macro_window"]))
        rows, d = MR.ticker_table(t, group, day, tags, opt, smh_ret, cfg)
        spec_rows += rows
        tight_rows += MR.ticker_table(t, group, day, tight, opt, smh_ret, cfg)[0]
        (chart_dir / f"{t}.svg").write_text(MR.svg_chart(t, d), encoding="utf-8")
        full = day.merge(opt, on="date", how="left") if len(opt) else day.assign(iv_atm=np.nan)
        full = full.merge(tight, on="date", how="left")
        bench = full["date"].map(spy_ret) if spy_ret is not None and t != "SPY" else 0.0
        full["abn"] = full["ret"] - bench
        quiet = full[(full["regime"] == "QUIET") & (full["date"] >= M["start"]) & (full["date"] <= M["end"])]
        base = float(quiet["abn"].abs().mean()) if len(quiet) else float("nan")   # mean, like the curve
        ev = ED.events(full["date"], earn, macro, fil, cfg,
                       text=FT.read_text_scores(root, t) if group != "benchmark" else None)
        ev = ev[(ev["date"] >= M["start"]) & (ev["date"] <= M["end"])]
        decay_paths.append(ED.paths(t, full, ev, base, cfg))
        decay_moves.append(ED.event_moves(t, full, ev, base, cfg))
        kept[t] = (group, day, opt, ev)
        big = d[d["unexplained"]].assign(a=lambda x: x["ret"].abs()).nlargest(5, "a")
        unexplained += [f"{t} {r.date.date()} {r.ret:+.1f}%" for r in big.itertuples()]
        per_ticker_sec.append(time.monotonic() - t0)
        print(f"{t}: done in {per_ticker_sec[-1]:.0f}s")
    allp = pd.concat([p for p in decay_paths if len(p)], ignore_index=True) if any(len(p) for p in decay_paths) \
        else pd.DataFrame()
    decay_sum, decay_curve = ED.summarize(allp, cfg)
    mv = [m for m in decay_moves if len(m)]
    stack = ED.stacking(pd.concat(mv, ignore_index=True), cfg) if mv else pd.DataFrame()
    sev = ED.severity_table(pd.concat(mv, ignore_index=True), cfg) if mv else pd.DataFrame()
    if len(decay_curve):
        decay_curve.to_csv(chart_dir / "decay_curves.csv", index=False)
    D = ED.settings(cfg)
    ks = [k for k in (-5, -1, 0, 1, 2, 3, 5, 10, 15, 20) if D["window"][0] <= k <= D["window"][1]]
    curve_rows = []
    for typ in (decay_sum["type"] if len(decay_sum) else []):
        c = decay_curve[decay_curve["type"] == typ].set_index("k")["abs_ratio"]
        curve_rows.append({"type": typ, **{f"d{k:+d}": round(float(c.get(k, np.nan)), 2) for k in ks}})
    windows = ED.measured_windows(decay_sum, decay_curve, cfg) if len(decay_sum) else {}
    chunk_rows, chunk_stats, steady = [], [], []
    for t, (group, day, opt, ev) in kept.items():
        ct = ED.chunk_tags(day["date"], ev, windows, cfg)
        chunk_rows += MR.ticker_table(t, group, day, ct, opt, smh_ret, cfg)[0]
        inwin = ct[(ct["date"] >= M["start"]) & (ct["date"] <= M["end"])]
        ch = ED.chunks(inwin)
        q = ch[ch["regime"] == "QUIET"]["days"]
        dd = day.set_index("date")
        dd = dd[(dd.index >= M["start"]) & (dd.index <= M["end"])]
        steady.append({"ticker": t, **ED.quiet_only(dd["ret"], ct.set_index("date")["regime"])})
        chunk_stats.append({"ticker": t, "event_chunks": int((ch["regime"] == "EVENT").sum()),
                            "quiet_chunks": int(len(q)), "median_quiet_chunk_days": float(q.median()) if len(q) else np.nan,
                            "longest_quiet_chunk": int(q.max()) if len(q) else 0,
                            "pct_event_days": round(float((inwin["regime"] == "EVENT").mean() * 100), 1)})
    cycle = ED.new_baseline(pd.concat(mv, ignore_index=True), windows, cfg) if mv else pd.DataFrame()
    secs = time.monotonic() - t_all
    disk = sum(p.stat().st_size for p in chart_dir.glob("*.svg"))
    n_full = M["extrapolate_names"]
    avg = float(np.mean(per_ticker_sec)) if per_ticker_sec else float("nan")

    def ratio(rows, col, group):
        df = pd.DataFrame(rows)
        if df.empty:
            return float("nan")
        g = df[df["group"] == group].groupby("regime")[col].mean()
        return round(float(g.get("EVENT", np.nan) / g.get("QUIET", np.nan)), 2) if "QUIET" in g else float("nan")

    cols = ["ticker", "group", "regime", "days", "pct_days", "avg_abs_move", "avg_abs_10d", "corr_smh",
            "iv_minus_rv", "spread_pct", "unexplained"]
    lines = [
        "# Mini test: QUIET vs EVENT days (Step 0, descriptive only)",
        f"Written {calgary_now()} (Calgary time). Not financial advice, research only. No pass/fail, no trading rule, "
        "no model, not a trial.",
        "",
        "Data as of: " + ", ".join(f"{k} stock {v['stock']} / options {v['options']}" for k, v in asof.items()),
        f"Window {M['start']} to {M['end']}. EVENT = {R['scheduled_window'][0]}..+{R['scheduled_window'][1]} trading days "
        f"around earnings, FOMC, CPI and jobs days, plus {R['unscheduled_days']} days after a news 8-K known at the open. "
        "QUIET = everything else. Tags never look at prices.",
        "",
        "Columns: avg_abs_move = average |daily move| %; avg_abs_10d = average |10-day move| %; corr_smh = daily "
        "correlation with SMH; iv_minus_rv = ATM 30-day IV minus the realised vol of the next "
        f"{M['rv_days']} days, vol points (positive = options were rich); spread_pct = median ATM 30-45 DTE call+put "
        "spread as % of mid; unexplained = QUIET days moving more than "
        f"{M['big_move_x']}x the ticker's median move.",
        "",
        "## Split table (the spec's window)",
        md_table(spec_rows, cols),
        "",
        "## Same table with macro = release day only (earnings window unchanged)",
        md_table(tight_rows, cols),
        "",
        "## Quick read (EVENT / QUIET ratios, AI core | control)",
        f"- avg |daily move|: {ratio(spec_rows, 'avg_abs_move', 'ai_core')} | {ratio(spec_rows, 'avg_abs_move', 'control')}"
        f" (tight macro: {ratio(tight_rows, 'avg_abs_move', 'ai_core')} | {ratio(tight_rows, 'avg_abs_move', 'control')})",
        f"- avg |10-day move|: {ratio(spec_rows, 'avg_abs_10d', 'ai_core')} | {ratio(spec_rows, 'avg_abs_10d', 'control')}",
        f"- IV minus realised: {ratio(spec_rows, 'iv_minus_rv', 'ai_core')} | {ratio(spec_rows, 'iv_minus_rv', 'control')}",
        "",
        "## Event decay: how hard each event type hits and how long until the stock is back to normal",
        "Descriptive only. Day 0 = first session that could react. x normal = |move vs SPY| divided by the ticker's "
        f"average QUIET-day move (1.0 = an ordinary day). Back to normal = stays under {D['normal_ratio']}x for "
        f"{D['normal_run']} days. IV ratio = ATM IV / IV before the event. Windows can overlap other events. "
        f"Types with fewer than {D['min_events']} events show no back-to-normal day.",
        md_table(decay_sum.to_dict("records") if len(decay_sum) else [],
                 ["type", "events", "tickers", "day0_x_normal", "median_abs_day0_pct", "days_to_normal_move",
                  "iv_day0_vs_before", "days_to_normal_iv", "median_car_5d", "median_abs_car_20d", "share_up_20d"]),
        "",
        "Average |move| (x normal) by day around the event:",
        md_table(curve_rows, ["type"] + [f"d{k:+d}" for k in ks]),
        "",
        "## Chunk view: event windows sized by each event type's own decay",
        "Each event type's window = Day 0 (or the day before, if that already moves) to the day its average move is "
        "back to normal, measured above: "
        + ", ".join(f"{k} {a:+d}..{b:+d}" for k, (a, b) in windows.items())
        + f". Types without enough events use {tuple(ED.settings(cfg)['chunk_fallback'])}. Measured on this same "
        "history, so this is a description; a pass/fail test must freeze the windows from earlier years first.",
        md_table(chunk_stats, ["ticker", "pct_event_days", "event_chunks", "quiet_chunks", "median_quiet_chunk_days",
                               "longest_quiet_chunk"]),
        "",
        "Split table with these chunks:",
        md_table(chunk_rows, cols),
        "",
        "## Quiet vs quiet: how much steadier is the stock with the event chunks taken out?",
        "Daily % moves, 2020 to 2025. vol = daily standard deviation; fat_tails = excess kurtosis (0 = bell curve, "
        "higher = more freak days); 3sd days = share of days moving more than 3 standard deviations. The QUIET series "
        "is stitched from quiet chunks, so removing event days lowers vol by construction: the useful read is HOW MUCH.",
        md_table(steady, ["ticker", "vol_full", "vol_quiet", "steadier_x", "fat_tails_full", "fat_tails_quiet",
                          "pct_3sd_days_full", "pct_3sd_days_quiet"]),
        "",
        "## Full cycle: did the stock's 'normal' change after the news faded?",
        f"Per event: the {ED.settings(cfg)['baseline_days']} trading days before its window vs the "
        f"{ED.settings(cfg)['baseline_days']} days after it faded (window end from the decay above). drift = average "
        "daily move vs SPY (%/day); vol = daily standard deviation (%). Other events can sit inside these stretches.",
        md_table(cycle.to_dict("records") if len(cycle) else [],
                 ["type", "n", "drift_before_pct_day", "drift_after_pct_day", "vol_before_pct", "vol_after_pct",
                  "vol_after_vs_before"]),
        "",
        "## Good news vs bad news: severity buckets (-3 worst .. +3 best)",
        "Severity comes from rules known at the Day-0 open, never from the move: earnings = EPS beat/miss vs estimate "
        f"(>= {ED.settings(cfg)['severity']['earnings_big_surprise_pct']}% = +/-2); 8-K type: restatement -3, late filing / "
        "cyber / impairment -2, restructuring -1; officer changes, deals and press releases are 0 (direction unknown "
        "from the type alone)"
        + (". driver_lab.filing_text.use_severity is ON: a scored 8-K uses its keyword severity instead (rules in "
           "config, hits in store/filings_text). " if (cfg["driver_lab"].get("filing_text") or {}).get("use_severity")
           else ". ") + "day0 = move vs SPY on Day 0 (NOT tradable on daily data: the jump "
        "happens at the open); drift = what came AFTER, days +1..+5 and +1..+20 (the part daily data could trade). "
        "t is a plain descriptive t, not a test.",
        md_table(sev.to_dict("records") if len(sev) else [],
                 ["severity", "n", "types", "day0_mean_pct", "share_day0_up", "drift_1_5_pct", "t_1_5", "drift_1_20_pct",
                  "t_1_20"]),
        "",
        "## Stacking: when events overlap, do the moves add up or multiply?",
        f"Company events whose Day 0s fall within {ED.settings(cfg)['stack_days']} trading days form a stack. actual = "
        f"|move vs SPY| over the stack (x normal); sum of singles = what each event type moves when it happens alone. "
        "median_ratio > 1 = bigger than the sum. second_event_vs_alone = the 2nd event's Day-0 move vs the same "
        "type alone. Direction is read from each event's own Day-0 move (after the fact: description, not a signal). "
        "Compare a stack's median_ratio with the single-event row's (moves are skewed, so a single event's own "
        "ratio sits below 1): a stack well above the single-event ratio = the events amplify each other.",
        md_table(stack.to_dict("records") if len(stack) else [],
                 ["kind", "n", "n_with_baseline", "avg_actual_x_normal", "avg_sum_of_singles", "median_ratio",
                  "share_more_than_sum", "second_event_vs_alone"]),
        "",
        "By combination (which event types piled up). vs_single_ref > 1 = this combo moves more, relative to the sum "
        "of its parts, than a lone event does: the events amplify; < 1 = they overlap or cancel. Small n = anecdote.",
        md_table(stack.attrs["combos"].to_dict("records") if len(stack) and len(stack.attrs.get("combos", [])) else [],
                 ["combo", "n", "same_direction", "avg_actual_x_normal", "avg_sum_of_singles", "median_ratio",
                  "vs_single_ref"]),
        "",
        "Not dateable on free data yet: product launches, index additions, deal rumours, filing deadlines that were met "
        "(only missed ones show up, as NT filings). Full curves: reports/mini_regime/decay_curves.csv.",
        "",
        "## Biggest QUIET-day moves (UNEXPLAINED: check these are not missed events)",
        *[f"- {u}" for u in unexplained],
        "",
        "## Data gaps",
        *([f"- {g}" for g in gaps] or ["- none found"]),
        "",
        "## Time and disk",
        f"- This run: {secs:.0f}s for {len(per_ticker_sec)} tickers ({avg:.0f}s each), charts {disk / 1e6:.2f} MB.",
        f"- Full version (~{n_full} names): about {avg * n_full / 60:.0f} min and {disk / max(len(per_ticker_sec), 1) * n_full / 1e6:.1f} MB "
        "of report files, using data already in the store (no new download except missing names).",
        "",
        "Charts: reports/mini_regime/<TICKER>.svg (open in a browser).",
    ]
    (out_dir / "mini_regime_test.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out_dir / 'mini_regime_test.md'} ({secs:.0f}s)")
