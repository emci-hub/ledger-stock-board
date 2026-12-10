"""Model scoreboard for /signals: each specialist, its job, what it covers and how it has done (display only).

Built by train.py into <data_root>/reports/scoreboard.json and sent by `push_signals.py --scoreboard`.
Test numbers are the unseen years before the holdout (never the holdout). Live numbers are counted on the
site from closed paper tickets, so the two are never blended. Every job sentence is made from config numbers.
"""
from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pandas as pd

from .split import time_split
from .strategies import REGISTRY
from .train_baseline import metrics

SCHEMA = "crowd-signal-scoreboard/1"


def strategy_job(name: str) -> str:
    fn = REGISTRY.get(name)
    doc = inspect.getdoc(fn) if fn else ""
    return " ".join((doc or "").split()) or name


def specialist_job(bucket: dict, labels_cfg: dict) -> str:
    # Plain words for family readers (rule 2); every number still comes from config.
    return (f"Each time one of its rules fires, it buys the option that ends in {bucket['min_dte']}-{bucket['max_dte']} days "
            f"with a target price closest to today's stock price. It takes the win when the option is worth "
            f"{labels_cfg['target_multiple']:g}x what it cost, cuts the loss at {labels_cfg['stop_multiple']:g}x, "
            f"and gives up once {labels_cfg['timeout_fraction_of_dte']:.0%} of the time left is used. Pretend money only.")


def _clean(d: dict) -> dict:
    return {k: (None if (isinstance(v, float) and pd.isna(v)) else v) for k, v in d.items()}


def ticker_stats(labels: pd.DataFrame, cfg: dict) -> dict | None:
    """Per ticker x setup x expiry bucket, from the labelled past cases (dial signals.ticker_board).
    Only cases that signalled before the locked holdout (training.holdout_start) are counted, so the holdout
    stays unseen. closed = cases with a known exit; doubled = sold at the 2x target; avg = mean return after
    costs (labels already pay the spread and fees). Display only: the site never recomputes these."""
    if not (cfg["signals"].get("ticker_board") or {}).get("enabled"):
        return None
    end = pd.Timestamp(cfg["training"]["holdout_start"])
    trial = set(cfg["strategies"].get("trial") or [])
    lab = labels[pd.to_datetime(labels["signal_date"]) < end] if len(labels) else labels
    def stats(g):
        done = g[g["return_pct"].notna() & (g["outcome"] != "no_exit_data") & (pd.to_datetime(g["exit_date"]) < end)]
        n = len(done)
        return {"cases": int(len(g)), "closed": int(n),
                "doubled_pct": round(float((done["outcome"] == "target").mean() * 100), 1) if n else None,
                "win_pct": round(float((done["return_pct"] > 0).mean() * 100), 1) if n else None,
                "avg_return_pct": round(float(done["return_pct"].mean()), 2) if n else None}

    rows = []
    for (t, s, b), g in (lab.groupby(["ticker", "strategy", "bucket"]) if len(lab) else []):
        rows.append({"ticker": t, "strategy": s, "bucket": b, **stats(g),
                     "first": str(pd.Timestamp(g["signal_date"].min()).date()),
                     "last": str(pd.Timestamp(g["signal_date"].max()).date()), "trial": s in trial})
    live = lab[~lab["strategy"].isin(trial)] if len(lab) else lab          # totals: setups that can pick only
    totals = {t: stats(g) for t, g in (live.groupby("ticker") if len(live) else [])}
    return {"until": str(end.date()), "min_cases": int(cfg["signals"]["ticker_board"]["min_cases"]),
            "rows": rows, "totals": totals}


def build(labels: pd.DataFrame, tiers: pd.DataFrame, cfg: dict, settings_id: str, specialists: dict,
          suite: dict | None = None, tier_bt: dict | None = None) -> dict:
    """specialists: {name: bucket} for the specialists listed in config signals.specialists."""
    tier_of = dict(zip(tiers["ticker"], tiers["tier"]))
    lab = labels.assign(tier=labels["ticker"].map(tier_of)) if len(labels) else labels
    lab = lab[lab["tier"] == "FULL"] if len(lab) else lab
    lab = lab[lab["outcome"] != "no_exit_data"] if len(lab) else lab
    train, test = time_split(lab, cfg) if len(lab) else (lab, lab)
    out = []
    for name, bucket in specialists.items():
        b = cfg["labels"]["buckets"][bucket]
        tr, te = (x[x["bucket"] == bucket] if len(x) else x for x in (train, test))
        strategies = []
        for s in cfg["strategies"]["enabled"]:
            str_tr = tr[tr["strategy"] == s] if len(tr) else tr
            str_te = te[te["strategy"] == s] if len(te) else te
            strategies.append({"strategy": s, "job": strategy_job(s),
                               "trial": s in set(cfg["strategies"].get("trial") or []),
                               "tickers": sorted(set(str_tr.get("ticker", [])) | set(str_te.get("ticker", []))),
                               "train": _clean(metrics(str_tr["return_pct"] if len(str_tr) else pd.Series(dtype=float))),
                               "test": _clean(metrics(str_te["return_pct"] if len(str_te) else pd.Series(dtype=float)))})
        sb = (suite or {}).get(bucket)
        engine = {"name": sb["winner"], "why": sb["why"], "scores": sb["engines"].get(sb["winner"])} if sb else \
            {"name": "counted", "why": "model suite not run (dial model.suite.enabled is off)", "scores": None}
        tickers = sorted(set(tr.get("ticker", [])) | set(te.get("ticker", []))) if len(lab) else []
        out.append({"name": name, "bucket": bucket, "job": specialist_job(b, cfg["labels"]),
                    "odds_engine": engine, "tickers": tickers, "strategies": strategies,
                    "risk_tiers": [{"tier": k, **_clean(v)} for k, v in (tier_bt or {}).get("buckets", {}).get(bucket, {}).items()] or None,
                    "train": _clean(metrics(tr["return_pct"] if len(tr) else pd.Series(dtype=float))),
                    "test": _clean(metrics(te["return_pct"] if len(te) else pd.Series(dtype=float)))})
    return {"schema": SCHEMA, "paper_only": True, "settings_id": settings_id,
            "min_trades": cfg["data_check"]["strict"]["min_test_trades"],   # fewer test trades = "still learning"
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "test_period": {"from": cfg["split"]["test_start"], "to": cfg["training"]["holdout_start"]},
            "risk_tier_luck": (tier_bt or {}).get("luck"),
            "trial": sorted(cfg["strategies"].get("trial") or []),
            **({"ticker_stats": ts} if (ts := ticker_stats(labels, cfg)) else {}),
            "specialists": out}
