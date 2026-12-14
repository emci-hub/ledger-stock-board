"""Jensen Dec 10 fixture + walk-forward door calibration (ANCHOR-PREREG Amendment 9). Existing database only, $0. The data freeze is enforced in code."""
from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA
from . import league_tags as LT
from . import league_timeline as TL


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["fixture"]


def freeze_bars(bars: dict, asof: pd.Timestamp) -> dict:
    return {t: b[b.index <= asof] for t, b in bars.items()}


def freeze_news(news: pd.DataFrame, asof: pd.Timestamp, cfg: dict) -> pd.DataFrame:
    """Headlines up to the freeze day's cutoff hour (ET); nothing later exists as far as the app can tell."""
    S = settings(cfg)
    cut = pd.Timestamp(f"{asof.date()} {S['freeze_cutoff_et']}", tz=cfg["league"]["anchor"]["market_tz"]).tz_convert("UTC")
    return news[pd.to_datetime(news["time"], utc=True) <= cut]


def frozen_doors(root: Path, cfg: dict, bars_full: dict, news_full: pd.DataFrame, read_options, wts_fn) -> dict:
    """What the app would have shown on the as-of close for the fixture event. Everything is cut BEFORE it is built."""
    S = settings(cfg)
    asof = pd.Timestamp(S["asof"])
    bars = freeze_bars(bars_full, asof)
    news = freeze_news(news_full, asof, cfg)
    tags = LT.tag_news(news, bars, cfg) if len(news) else pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing"])
    c2 = copy.deepcopy(cfg)
    ev = S["event"]
    c2["league"]["anchor"]["timeline"]["manual_events"] = [{"tickers": [S["ticker"]], "date": ev["date"], "timing": ev["timing"], "sign": 0, "type": ev["type"], "label": ev["label"], "scope": "own"}]
    wts = wts_fn(bars)
    now = pd.Timestamp(f"{asof.date()} 21:00", tz="UTC")
    ro = (lambda store, t, c, years=None: _cut(read_options(store, t, c, years=years), asof)) if read_options else None
    doc = TL.build_timeline(root, c2, now, bars, wts, [], pd.DataFrame(columns=["ticker", "date", "timing", "source", "sign", "note"]), tags, pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing", "headline"]), ro)
    return {"doc": doc, "tags_used": len(tags), "last_bar": str(max(b.index[-1] for b in bars.values()).date()), "news_last": str(pd.to_datetime(news["time"], utc=True).max()) if len(news) else None}


def _cut(o: pd.DataFrame, asof: pd.Timestamp) -> pd.DataFrame:
    return o if o is None or o.empty else o[pd.to_datetime(o["date"]) <= asof]


def grade(door_doc: dict, bars_full: dict, cfg: dict, read_options, root: Path) -> dict:
    S = settings(cfg)
    t = S["ticker"]
    ev = next(e for e in door_doc["doc"]["by_ticker"][t]["events"] if e["label"] == S["event"]["label"])
    b, spy = bars_full[t], bars_full["SPY"]
    d0 = pd.Timestamp(S["event"]["date"])
    i = b.index.get_loc(d0)
    actual = TL._ex(b, spy, "close", "close", i - 1, i)
    nxt = TL._ex(b, spy, "close", "close", i, i + 1) if i + 1 < len(b) else np.nan
    loc = TL.close_loc(b, d0)
    d = ev["doors"]
    out = {"event": ev["label"], "state": ev["state"], "frozen_as_of": S["asof"], "actual_day_move_pct": round(actual, 2), "actual_next_move_pct": None if not np.isfinite(nxt) else round(nxt, 2),
           "close_location": None if not np.isfinite(loc) else round(loc, 2), "shown_on_asof": ev["text"], "implied": ev.get("implied")}
    if d.get("thin") or not d.get("good"):
        out["grade"] = "doors were thin on the freeze day; nothing to grade against"
        return out
    door = "good" if actual > 0 else "bad"
    est = d[door]["move"]
    hist = d  # case counts
    out.update({"door_happened": door, "stated_chance_of_that_door": d[door]["p"], "estimate_for_that_door_pct": est, "actual_minus_estimate_pct": round(actual - est, 2) if est is not None else None,
                "good_door": d["good"], "bad_door": d["bad"], "history_cases": d["n"],
                "actual_abs_vs_implied": None if not ev.get("implied") else {"actual_abs": round(abs(actual), 2), "implied": ev["implied"]["pct"], "ratio": round(abs(actual) / ev["implied"]["pct"], 2)}})
    return out


def earnings_backtest(root: Path, cfg: dict, bars: dict, tickers: list[str], read_options=None) -> dict:
    """Walk-forward: for report k the doors use reports before k only. Calibration of the stated chance of a good outcome, bracket coverage, and realized vs implied."""
    S = settings(cfg)
    T = cfg["league"]["anchor"]["timeline"]
    mn = int(T["min_n_doors"])
    rows = []
    for t in tickers:
        ed = TL.earnings_days(root, t, bars, 400)
        m = ed["move"].to_numpy()
        for k in range(mn, len(ed)):
            prior = pd.Series(m[:k]).dropna()
            if len(prior) < mn or not np.isfinite(m[k]):
                continue
            up, dn = prior[prior > 0], prior[prior < 0]
            rows.append({"ticker": t, "landing": ed["landing"].iloc[k], "p_good": len(up) / len(prior), "A": up.mean() if len(up) else np.nan, "B": dn.mean() if len(dn) else np.nan,
                         "lo": prior.min(), "hi": prior.max(), "p25": prior.quantile(.25), "p75": prior.quantile(.75), "actual": m[k], "n_prior": len(prior)})
    d = pd.DataFrame(rows)
    if d.empty:
        return {"n": 0}
    d["good"] = (d["actual"] > 0).astype(float)
    brier = float(((d["p_good"] - d["good"]) ** 2).mean())
    bk = S["reliability_buckets"]
    d["bucket"] = pd.cut(d["p_good"], bk, include_lowest=True)
    rel = d.groupby("bucket", observed=True).agg(cases=("good", "size"), stated=("p_good", "mean"), realized=("good", "mean")).reset_index()
    rel["bucket"] = rel["bucket"].astype(str)
    door_est = np.where(d["actual"] > 0, d["A"], d["B"])
    inside_mm = ((d["actual"] >= d["lo"]) & (d["actual"] <= d["hi"])).mean()
    side = np.where(d["actual"] > 0, 1, -1)
    # middle half of the door that happened: between that side's 25th and 75th percentile of prior (simplified to the overall p25/p75 span when the side is thin)
    inside_iqr = ((d["actual"] >= d["p25"]) & (d["actual"] <= d["p75"])).mean()
    # shrinkage toward 50%: p' = 0.5 + k (p - 0.5); k = least squares through the origin of (good - 0.5) on (p - 0.5), clipped to 0..1.
    def kfit(x):
        den = float(((x["p_good"] - 0.5) ** 2).sum())
        return float(np.clip(((x["p_good"] - 0.5) * (x["good"] - 0.5)).sum() / den, 0, 1)) if den > 0 else 1.0

    def brier_k(x, k):
        return float(((0.5 + k * (x["p_good"] - 0.5) - x["good"]) ** 2).mean())
    k_all = kfit(d)
    ds = d.sort_values("landing").reset_index(drop=True)
    cut = int(len(ds) * 0.6)
    k_tr = kfit(ds.iloc[:cut])
    te = ds.iloc[cut:]
    d["p_shrunk"] = 0.5 + k_all * (d["p_good"] - 0.5)
    rel2 = d.assign(bucket=pd.cut(d["p_shrunk"], bk, include_lowest=True)).groupby("bucket", observed=True).agg(cases=("good", "size"), stated=("p_shrunk", "mean"), realized=("good", "mean")).reset_index()
    rel2["bucket"] = rel2["bucket"].astype(str)
    shrink = {"k_all": round(k_all, 3), "k_fit_first_60pct": round(k_tr, 3), "brier_before_all": round(brier, 4), "brier_after_all": round(brier_k(d, k_all), 4),
              "holdout_last_40pct": {"n": int(len(te)), "brier_before": round(brier_k(te, 1.0), 4), "brier_after_with_k_from_first_60pct": round(brier_k(te, k_tr), 4)}, "reliability_after": rel2}
    out = {"shrink": shrink, "n": int(len(d)), "tickers": int(d["ticker"].nunique()), "brier": round(brier, 4), "brier_coin": 0.25, "reliability": rel, "inside_prior_min_max": round(float(inside_mm), 3),
           "inside_prior_middle_half": round(float(inside_iqr), 3), "mean_abs_actual_pct": round(float(d["actual"].abs().mean()), 2),
           "door_estimate_error_pct": round(float(np.nanmean(np.abs(d["actual"] - door_est))), 2), "thin": len(d) < int(S["min_n_backtest"])}
    if read_options is not None:
        ratios = []
        for t, g in d.groupby("ticker"):
            for r in g.itertuples():
                prev = bars[t].index[bars[t].index.get_loc(r.landing) - 1] if bars[t].index.get_loc(r.landing) > 0 else None
                if prev is None:
                    continue
                im = TL.implied_move(root, cfg, t, r.landing, read_options, asof=prev)
                if im and im["asof"] == str(prev.date()):
                    ratios.append((abs(r.actual) / im["pct"], im["pct"], abs(r.actual)))
        if ratios:
            a = np.array(ratios)
            out["implied"] = {"events": len(a), "mean_actual_over_implied": round(float(a[:, 0].mean()), 2), "share_actual_below_implied": round(float((a[:, 0] < 1).mean()), 3),
                              "mean_implied_pct": round(float(a[:, 1].mean()), 2), "mean_actual_abs_pct": round(float(a[:, 2].mean()), 2)}
    return out


def report_md(fx: dict, bt: dict, frozen: dict) -> str:
    L = ["# Jensen Dec 10 fixture (data frozen at the Dec 9 close) and door calibration", "",
         f"Freeze check: last stored bar {frozen['last_bar']}, newest headline used {frozen['news_last']}, tags in history {frozen['tags_used']}.", "", "## What the app showed on Dec 9", "", fx["shown_on_asof"], "", "## Graded against the actual Dec 10", ""]
    for k, v in fx.items():
        if k not in ("shown_on_asof",):
            L.append(f"- {k}: {v}")
    L += ["", "## Walk-forward calibration on earnings days (doors from earlier reports only)", ""]
    if bt.get("n", 0) == 0:
        L.append("no events")
    else:
        L += [f"- events {bt['n']} across {bt['tickers']} tickers{' (THIN)' if bt['thin'] else ''}; Brier {bt['brier']} vs coin {bt['brier_coin']}",
              f"- actual inside the prior min-max {bt['inside_prior_min_max']}, inside the prior middle half {bt['inside_prior_middle_half']}; mean actual |move| {bt['mean_abs_actual_pct']}%; door estimate error {bt['door_estimate_error_pct']}% on average",
              "- reliability (stated chance of a good outcome vs what happened):", "```\n" + bt["reliability"].to_string(index=False) + "\n```", f"- implied-move check: {bt.get('implied', 'no stored options for these events')}"] + (
        ["", "## Door percentages shrunk toward 50% (calibration before / after; move sizes unchanged)", f"- k (all {bt['n']} events) = {bt['shrink']['k_all']}; k fit on the first 60% by date = {bt['shrink']['k_fit_first_60pct']}",
         f"- Brier before {bt['shrink']['brier_before_all']} -> after {bt['shrink']['brier_after_all']} (coin 0.25); in-sample, one parameter",
         f"- Holdout (last 40% by date, n={bt['shrink']['holdout_last_40pct']['n']}): before {bt['shrink']['holdout_last_40pct']['brier_before']} -> after {bt['shrink']['holdout_last_40pct']['brier_after_with_k_from_first_60pct']} using the k from the first 60%",
         "- reliability AFTER shrink (stated vs realized):", "```\n" + bt["shrink"]["reliability_after"].to_string(index=False) + "\n```",
         "Turning it on = set `league.anchor.timeline.door_shrink` apply true and k to the value above (dial, default off)."] if bt.get("shrink") else [])
    return "\n".join(L) + "\n"


def run(root: Path, cfg: dict) -> str:
    from .clean_options import read_options
    from . import league_prop as LP, league_audit as AU
    S = settings(cfg)
    P = cfg["league"]["anchor"]["pillars"]
    tab = root / cfg["paper_desk"]["day"]["table_file"]
    tickers = sorted(pd.read_parquet(tab, columns=["ticker"])["ticker"].unique())
    abn, smh = AU._wide(root, sorted(set(tickers) | set(P["named"])), P["start"])
    bars = {t: b for t in abn.columns if (b := LA._bars(root, t)) is not None}
    spy = LA._bars(root, "SPY")
    bars["SPY"] = spy
    news = LT.load_news(root)
    layers = LP.layer_map(root, cfg)

    def wts_fn(frozen_bars):
        a2, s2 = abn[abn.index <= pd.Timestamp(S["asof"])], (smh[smh.index <= pd.Timestamp(S["asof"])] if smh is not None else None)
        return LP.pair_weights(a2, s2, [p for p in P["named"] if p in a2], cfg, layers)
    fz = frozen_doors(root, cfg, bars, news, read_options, wts_fn)
    fx = grade(fz, bars, cfg, read_options, root)
    bt = earnings_backtest(root, cfg, bars, tickers, read_options)
    md = report_md(fx, bt, fz)
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "league_report_fixture.md").write_text(md, encoding="utf-8")
    return md
