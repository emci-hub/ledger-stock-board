"""Volatility target, "cheap or rich" (edge-reset chunk C, dial `vol_target`, default off). Report only.

Direction calls came out a coin flip (AUC ~0.52). The one option signal with a long research record is volatility:
is the option's implied vol (IV) too high or too low for the move that followed? (Goyal & Saretto 2009, JFE.)

Step 1, rows: for every chain day, the ATM IV (same 30-day-style IV as the split brain) and the realized vol of
the next H trading days: rv_H = stdev(daily log returns over the next H days) x sqrt(252). Target gap_H = rv_H - IV.
gap > 0 = the option was cheap (the stock moved more than priced in); gap < 0 = rich.
Plus a check in money: an ATM straddle bought at the ASK on both legs (+ fees) and sold at the BID on day t+H
(- fees), same rule as the labels. Missing leg quote = no straddle number, never a guessed price.

Step 2, the judge: a pooled boosting model on the split-brain features predicts gap_H, walk-forward (each test
year trains only on rows whose move was known before it starts). Compared with the naive forecast
"next month's realized = last 20 days' realized" (rank correlation and R^2), and the straddle's average return
by predicted decile: if the model is right, the "cheap" end should lose less than the "rich" end.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import r2_score

from .clean_options import read_options
from .features import STOCK_FEATURES, atm_iv_series, stock_features, vol_features, vol_settings
from .move_model import MOVE_FEATURES, _reg


def settings(cfg: dict) -> dict:
    return cfg.get("vol_target") or {}


def enabled(cfg: dict) -> bool:
    return bool(settings(cfg).get("enabled"))


def _straddle(chain: pd.DataFrame, und: float, V: dict):
    """(expiry, strike) of the ATM straddle: expiry nearest target_dte inside [min_dte, max_dte], strike nearest
    the stock with a real two-sided quote on BOTH legs. None if there is none."""
    c = chain[chain["dte"].between(V["min_dte"], V["max_dte"]) & (chain["bid"] > 0) & (chain["ask"] > chain["bid"])]
    if c.empty or und is None or pd.isna(und):
        return None
    both = c.groupby(["expiry", "strike"])["type"].nunique()
    both = both[both == 2].reset_index()
    if both.empty:
        return None
    dte = c.drop_duplicates("expiry").set_index("expiry")["dte"]
    both = both.assign(_d=(both["expiry"].map(dte) - V["target_dte"]).abs(), _k=(both["strike"] - und).abs())
    r = both.sort_values(["_d", "_k"]).iloc[0]
    return r["expiry"], float(r["strike"])


def ticker_rows(ticker: str, stock: pd.DataFrame, options: pd.DataFrame, cfg: dict,
                earnings: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per chain day: features known at that close, rv_H, gap_H, straddle_ret_H, end_H."""
    V, L = settings(cfg), cfg["labels"]
    fee = L["fee_per_contract"] / L["contract_multiplier"]
    stock = stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date").reset_index(drop=True)
    if options.empty or stock.empty:
        return pd.DataFrame()
    feats = stock_features(stock).set_index("date")
    raw = stock.set_index("date")["close"]
    logret = np.log(stock["adj_close"].astype("float64")).diff().to_numpy()
    pos = {d: i for i, d in enumerate(stock["date"])}
    by_day = dict(tuple(options.groupby("date")))
    ivs = atm_iv_series(by_day, lambda d: raw.get(d), vol_settings(cfg)["target_dte"])
    quote = {(d, e, k, t): (b, a) for d, e, k, t, b, a in
             options[["date", "expiry", "strike", "type", "bid", "ask"]].itertuples(index=False)}
    rows = []
    for d in sorted(by_day)[::max(int(V["day_stride"]), 1)]:
        i, iv = pos.get(d), ivs.get(d, np.nan)
        if i is None or pd.isna(iv) or iv < V["min_iv"]:
            continue
        row = {"ticker": ticker, "date": d, "iv_atm": iv}
        row.update({f: feats[f].get(d, np.nan) for f in STOCK_FEATURES})
        vf = vol_features(by_day[d], raw.get(d), d, ivs, feats["realized_vol_20"].get(d, np.nan), earnings, cfg)
        row.update({k: vf[k] for k in MOVE_FEATURES if k in vf})
        st = _straddle(by_day[d], raw.get(d), V)
        cost = None
        row["close"] = raw.get(d)
        row["straddle_spread_pct"] = np.nan
        if st is not None:
            qc, qp = quote.get((d, st[0], st[1], "C")), quote.get((d, st[0], st[1], "P"))
            cost = qc[1] + qp[1] + 2 * fee
            mid = (qc[0] + qc[1] + qp[0] + qp[1]) / 2
            row["straddle_spread_pct"] = (qc[1] + qp[1] - qc[0] - qp[0]) / mid * 100 if mid > 0 else np.nan
        for h in V["horizons"]:
            ok = i + h < len(logret)
            row[f"rv_{h}"] = float(np.std(logret[i + 1:i + h + 1], ddof=1) * np.sqrt(252)) if ok and h > 1 else np.nan
            row[f"gap_{h}"] = row[f"rv_{h}"] - iv
            row[f"end_{h}"] = stock["date"].iloc[i + h] if ok else pd.NaT
            ret = np.nan
            if ok and cost:
                x = stock["date"].iloc[i + h]
                qc, qp = quote.get((x, st[0], st[1], "C")), quote.get((x, st[0], st[1], "P"))
                if qc and qp and pd.notna(qc[0]) and pd.notna(qp[0]):
                    ret = ((qc[0] + qp[0] - 2 * fee) / cost - 1) * 100
            row[f"straddle_ret_{h}"] = ret
        rows.append(row)
    return pd.DataFrame(rows)


def build_rows(cfg: dict, data_root, tickers: list[str], log=print) -> pd.DataFrame:
    from .progress import Progress
    store = data_root / "store"
    frames = []
    prog = Progress(len(tickers), "vol target rows", log)
    for t in tickers:
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            prog.done_one(f"{t}: no stock prices, skipped")
            continue
        ep = store / "earnings" / f"{t}.parquet"
        df = ticker_rows(t, pd.read_parquet(sp), read_options(store, t, cfg), cfg,
                         pd.read_parquet(ep) if ep.exists() else None)
        prog.done_one(f"{t}: {len(df)} vol rows")
        if len(df):
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _folds(cfg: dict):
    s = cfg["model"]["suite"]
    start, hold = pd.Timestamp(s["walk_forward_start"]), pd.Timestamp(cfg["training"]["holdout_start"])
    while start < hold:
        end = min(start + pd.DateOffset(months=s["fold_months"]), hold)
        yield start, end
        start = end


def predictions(rows: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Out-of-sample predicted gap per (ticker, date, h): every prediction comes from a model trained only on
    rows whose move was known before the test year began. Columns: ticker, date, h, pred_gap, naive_gap, gap,
    straddle_ret."""
    V = settings(cfg)
    if rows is None or rows.empty:
        return pd.DataFrame(columns=["ticker", "date", "h", "pred_gap", "naive_gap", "gap", "straddle_ret"])
    hold = pd.Timestamp(cfg["training"]["holdout_start"])
    w = pd.Timestamp(cfg["training"]["window_start"])
    rows = rows[pd.to_datetime(rows["date"]) >= w]
    out = []
    for h in V["horizons"]:
        known = rows[rows[f"gap_{h}"].notna() & (pd.to_datetime(rows[f"end_{h}"]) < hold)]
        for start, end in _folds(cfg):
            tr = known[pd.to_datetime(known[f"end_{h}"]) < start]
            te = known[(pd.to_datetime(known["date"]) >= start) & (pd.to_datetime(known["date"]) < end)]
            if len(tr) < V["min_train_rows"] or te.empty:
                continue
            X = lambda d: d.reindex(columns=MOVE_FEATURES).astype("float64")
            m = _reg(V, cfg["model"]["random_seed"]).fit(X(tr), tr[f"gap_{h}"].to_numpy(dtype="float64"))
            out.append(pd.DataFrame({"ticker": te["ticker"].to_numpy(), "date": te["date"].to_numpy(), "h": h,
                                     "pred_gap": m.predict(X(te)),
                                     "naive_gap": (te["realized_vol_20"] - te["iv_atm"]).to_numpy(),
                                     "gap": te[f"gap_{h}"].to_numpy(),
                                     "straddle_ret": te[f"straddle_ret_{h}"].to_numpy()}))
    return pd.concat(out, ignore_index=True) if out else predictions(None, cfg)


def run(rows: pd.DataFrame, cfg: dict, pred: pd.DataFrame | None = None) -> dict:
    """{"horizons": {h: {n, model: {spearman, r2}, naive: {...}, deciles: [...]}}}. pred = predictions(rows)
    when already made (train.py reuses them for the premium test)."""
    V = settings(cfg)
    pred = predictions(rows, cfg) if pred is None else pred
    res = {"horizons": {}, "n_rows": int(len(rows)) if rows is not None else 0}
    for h, g in pred.groupby("h"):
        sc = {}
        for name, col in (("model", "pred_gap"), ("naive", "naive_gap")):
            ok = g[col].notna() & g["gap"].notna()
            sc[name] = {"spearman": round(float(spearmanr(g.loc[ok, col], g.loc[ok, "gap"])[0]), 4) if ok.sum() > 2 else None,
                        "r2": round(float(r2_score(g.loc[ok, "gap"], g.loc[ok, col])), 4) if ok.sum() > 2 else None}
        dec = []
        if len(g) >= V["deciles"]:
            q = pd.qcut(g["pred_gap"].rank(method="first"), V["deciles"], labels=False)
            for k, d in g.groupby(q):
                r = d["straddle_ret"].dropna()
                dec.append({"decile": int(k) + 1, "pred_gap": round(float(d["pred_gap"].mean()), 4),
                            "actual_gap": round(float(d["gap"].mean()), 4), "straddles": int(len(r)),
                            "straddle_avg_pct": round(float(r.mean()), 2) if len(r) else None,
                            "straddle_t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2)
                            if len(r) > 2 and r.std(ddof=1) > 0 else None})
        res["horizons"][int(h)] = {"n": int(len(g)), **sc, "deciles": dec,
                                   "long_straddle": _long_straddle(g, cfg)}
    return res


def _long_straddle(g: pd.DataFrame, cfg: dict) -> list[dict]:
    """Paper comparison emci asked for (2026-12-10): a LONG straddle (call + put, gains on a big move either way)
    bought every time vs only when the model says cheap (pred_gap > 0). Buying a straddle pays the volatility
    premium, so 'every time' is expected to lose; it only earns if the cheap call is right. Judged with the
    overlap t and the pre-registered bar. Not a picker: report rows only."""
    from .data_check import _bar
    from .train_baseline import block_t
    pre = cfg["data_check"].get("preregistered") or {}
    bar = _bar({"min_t": pre.get("min_t", 3.0), "alpha": pre.get("alpha", 0.05)}, 2)
    out = []
    for name, sub in (("every day", g), ("only when cheap", g[g["pred_gap"] > 0])):
        r = sub["straddle_ret"].dropna()
        t, blocks = block_t(r, pd.to_datetime(sub.loc[r.index, "date"]),
                            cfg["data_check"]["strict"]["overlap"]["block_days"]) if len(r) > 1 else (None, len(r))
        avg = round(float(r.mean()), 2) if len(r) else None
        out.append({"when": name, "n": int(len(r)), "avg_pct": avg, "t_block": t, "n_blocks": blocks,
                    "bar": round(bar, 2), "clears_bar": bool(t is not None and t >= bar and (avg or 0) > 0)})
    return out


def to_markdown(res: dict, cfg: dict) -> str:
    lines = ["# Vol target: is the option cheap or rich? (report only)", "",
             "Target = realized vol over the next H trading days minus the ATM implied vol at the close. "
             "Positive = the option was cheap; negative = rich. Every prediction is out of sample (walk-forward).",
             "Naive = 'next stretch looks like the last 20 days'. Rank corr 0 = no skill. "
             "Straddle = buy call + put at the ask, sell both at the bid H days later, fees in.",
             f"Rows: {res.get('n_rows', 0)}.", ""]
    if not res["horizons"]:
        lines.append("Not enough rows for a walk-forward test yet.")
    for h, r in res["horizons"].items():
        m, nv = r["model"], r["naive"]
        lines += [f"## {h} trading days ({r['n']} test rows)", "",
                  f"- Model: rank corr {m['spearman']}, R^2 {m['r2']}",
                  f"- Naive: rank corr {nv['spearman']}, R^2 {nv['r2']}", ""]
        if r.get("long_straddle"):
            lines += ["Long straddle (call + put, wins on a big move either way), paper only:", "",
                      "| buy it | n | avg return % | t (independent) | blocks | clears bar |", "|---|---|---|---|---|---|"]
            for x in r["long_straddle"]:
                lines.append(f"| {x['when']} | {x['n']} | {'—' if x['avg_pct'] is None else x['avg_pct']} | "
                             f"{'—' if x['t_block'] is None else x['t_block']} | {x['n_blocks']} | "
                             f"{'yes' if x['clears_bar'] else 'no'} (t >= {x['bar']}) |")
            lines.append("")
        if r["deciles"]:
            lines += ["| decile (1 = richest) | predicted gap | actual gap | straddles | avg return % | t |",
                      "|---|---|---|---|---|---|"]
            for d in r["deciles"]:
                lines.append(f"| {d['decile']} | {d['pred_gap']} | {d['actual_gap']} | {d['straddles']} | "
                             f"{'—' if d['straddle_avg_pct'] is None else d['straddle_avg_pct']} | "
                             f"{'—' if d['straddle_t'] is None else d['straddle_t']} |")
            lines.append("")
    lines += ["Same-week rows overlap (one market move), so these t values are generous: judge with the "
              "pre-registered bar, not on their own."]
    return "\n".join(lines) + "\n"
