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

from crowd_data import mini_regime as MR  # noqa: E402
from crowd_data.clean_options import read_options  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.regimes import load_macro, settings as reg_settings, tag  # noqa: E402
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
    spec_rows, tight_rows, gaps, unexplained, per_ticker_sec, asof = [], [], [], [], [], {}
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
        big = d[d["unexplained"]].assign(a=lambda x: x["ret"].abs()).nlargest(5, "a")
        unexplained += [f"{t} {r.date.date()} {r.ret:+.1f}%" for r in big.itertuples()]
        per_ticker_sec.append(time.monotonic() - t0)
        print(f"{t}: done in {per_ticker_sec[-1]:.0f}s")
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
