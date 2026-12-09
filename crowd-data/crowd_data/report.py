"""Write data_report.md: coverage, tiers and every flag, per ticker and source."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd


def _fmt(v):
    return "—" if v is None or (isinstance(v, float) and pd.isna(v)) else v


def build(checks: dict, tiers: pd.DataFrame, tier_log: pd.DataFrame, skipped: list[str], cfg: dict,
          crosscheck: pd.DataFrame | None, as_of: date) -> str:
    t = cfg["training"]
    tiers_by = tiers.set_index("ticker")
    lines = [
        "# crowd-data — data report", "",
        f"As of {as_of}. Training window {t['window_start']} to {t['holdout_start']} (holdout "
        f"{t['holdout_start']} to {t['holdout_end']} is locked and not counted). Research only.", "",
        "## Tiers", "",
    ]
    counts = tiers["tier"].value_counts()
    lines.append(" · ".join(f"**{k}** {int(counts.get(k, 0))}" for k in ("FULL", "PARTIAL", "NEW", "NO_DATA")))
    lines += ["", "FULL trains the model; PARTIAL is a separate out-of-sample check (\"thin sample\"); "
              "NEW is tracked but never trained or tested; NO_DATA has no stock prices in any source.", ""]

    flags: list[str] = []
    lines += ["## Stocks", "", "| Ticker | Tier | Reason | First | Last | Rows | Missing days | Missing % | Earnings rows |",
              "|---|---|---|---|---|---|---|---|---|"]
    for tk in sorted(checks):
        c, s = checks[tk], checks[tk]["stock"]
        tr = tiers_by.loc[tk] if tk in tiers_by.index else None
        lines.append(f"| {tk} | {_fmt(tr['tier'] if tr is not None else None)} | {_fmt(tr['reason'] if tr is not None else None)} "
                     f"| {_fmt(s['first'])} | {_fmt(s['last'])} | {s['rows']} | {_fmt(s['missing_days'])} "
                     f"| {_fmt(s['missing_pct'])} | {c['earnings_rows']} |")
        if s["missing_pct"] and s["missing_pct"] > cfg["tiers"]["max_missing_day_pct"]:
            flags.append(f"{tk}: {s['missing_pct']}% trading days missing (e.g. {', '.join(s['missing_sample'])})")
        if s["rows"] == 0:
            flags.append(f"{tk}: no stock data")

    lines += ["", "## Options", "",
              "| Ticker | Source | First | Last | Rows | Days | Days in window | Expiries/day | Bid=0 % | Ask<Bid % | Stale % |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for tk in sorted(checks):
        opts = checks[tk]["options"]
        if not opts:
            lines.append(f"| {tk} | none | — | — | 0 | — | — | — | — | — | — |")
            continue
        for src, o in opts.items():
            if not o.get("rows"):
                continue
            lines.append(f"| {tk} | {src} | {o['first']} | {o['last']} | {o['rows']} | {o['days']} | "
                         f"{o['days_in_training_window']} | {o['expiries_per_day_median']} | {o['bid0_pct']} | "
                         f"{o['crossed_pct']} | {o['stale_pct']} |")
            if o["crossed_pct"] > 0:
                flags.append(f"{tk} ({src}): {o['crossed_pct']}% crossed quotes (ask < bid), no mid computed")

    if crosscheck is not None and not crosscheck.empty:
        bad = crosscheck[crosscheck["flag"] == True]  # noqa: E712
        lines += ["", "## Adjusted-price cross-check", "",
                  f"{len(crosscheck)} sampled days checked, {len(bad)} over {cfg['crosscheck']['max_gap_pct']}%."]
        for _, r in bad.iterrows():
            flags.append(f"{r['ticker']} {r['date']}: adjusted close {r['ours']} vs {r['reference_name']} {r['reference']}")

    lines += ["", "## Tier changes this run", ""]
    if tier_log.empty:
        lines.append("None.")
    else:
        for _, r in tier_log.iterrows():
            lines.append(f"- {r['ticker']}: {_fmt(r['old_tier'])} → {r['new_tier']} ({r['reason']})")

    lines += ["", "## Skipped", ""] + ([f"- {s}" for s in skipped] or ["None."])
    lines += ["", "## Flags", ""] + ([f"- {f}" for f in flags] or ["None."])
    lines += ["", "## Missing by design", "",
              "- Open interest and option volume: only SPY, QQQ, IWM (lambdaclass). DoltHub has neither; they stay empty, never estimated.",
              "- DoltHub options: about 3 expiries 2–7 weeks out per day, from 2019. Longer-dated contracts are not in free data.",
              "- philippdubach's 104-symbol set went offline in 2026 and is not available.", ""]
    return "\n".join(lines)
