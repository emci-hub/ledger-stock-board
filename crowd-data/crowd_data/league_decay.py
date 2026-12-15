"""Per-type dose decay measured from our own history (emci 2026-12-15, build-list gap 6). For each headline type: how much bigger than an ordinary day is the market-adjusted move
on day 0, 1, 2 ... after the landing session, in units of the name's own usual size? The per-session fade factor is fitted from those excess sizes. Types with too few cases keep factor 1.0
and say so (never guessed). Used by the morning read: an event that landed `age` sessions ago carries dose x factor^age. $0, stored data only."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import league_anchor as LA
from . import league_tags as LT


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]["decay"]


def _ex_scaled(bars: pd.DataFrame, spy: pd.DataFrame, window: int) -> pd.Series:
    ex = bars["close"].pct_change() - spy["close"].pct_change().reindex(bars.index)
    scale = ex.abs().rolling(window, min_periods=60).median().shift(1) * 1.4826
    return (ex / scale).replace([np.inf, -np.inf], np.nan)


def measure(tags: pd.DataFrame, bars: dict, spy: pd.DataFrame, cfg: dict) -> dict:
    """tags: one row per ticker-day-type (ticker, day0, type). Returns {type: {n, excess_by_day, factor, measured}} plus the base level."""
    D = settings(cfg)
    K = int(D["max_lag"])
    xs = {t: _ex_scaled(b, spy, int(D["scale_window"])) for t, b in bars.items() if t != "SPY"}
    base = float(np.nanmean(np.concatenate([np.abs(x.dropna().to_numpy()) for x in xs.values()]))) if xs else float("nan")
    out = {}
    for typ, g in tags.groupby("type"):
        cols = {k: [] for k in range(K + 1)}
        for r in g.itertuples():
            x = xs.get(r.ticker)
            if x is None or pd.Timestamp(r.day0) not in x.index:
                continue
            i = x.index.get_loc(pd.Timestamp(r.day0))
            for k in range(K + 1):
                if i + k < len(x) and np.isfinite(x.iloc[i + k]):
                    cols[k].append(abs(float(x.iloc[i + k])))
        n = len(cols[0])
        exc = [float(np.mean(cols[k])) - base if cols[k] else None for k in range(K + 1)]
        measured = n >= int(D["min_n"]) and exc[0] is not None and exc[0] > float(D["min_day0_excess"])
        factor = 1.0
        if measured:
            ratios = [max(0.0, min(1.0, exc[k] / exc[0])) ** (1.0 / k) for k in range(1, K + 1) if exc[k] is not None]
            factor = float(np.clip(np.mean(ratios), float(D["factor_floor"]), 1.0)) if ratios else 1.0
        out[typ] = {"n": n, "excess_by_day": exc, "factor": round(factor, 3), "measured": bool(measured)}
    return {"base_abs_x": base, "types": out}


def run(root: Path, cfg: dict) -> str:
    news = LT.load_news(root)
    bars = {t: b for t in sorted(news["ticker"].unique()) if (b := LA._bars(root, t)) is not None}
    spy = LA._bars(root, "SPY")
    tags = LT.tag_news(news, bars, cfg)
    res = measure(tags, bars, spy, cfg)
    p = root / cfg["league"]["out_dir"] / "type_decay.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(res))
    L = ["# Per-type dose decay (measured from stored headlines; $0)", "", f"Ordinary day = {res['base_abs_x']:.2f} x the name's usual size. Excess = mean |move| minus that. Factor = fade per session (1.0 = not measured).", "",
         "| type | n | excess d0 | d1 | d2 | d3 | factor | measured |", "|---|---|---|---|---|---|---|---|"]
    for t, v in sorted(res["types"].items(), key=lambda kv: -kv[1]["n"]):
        e = v["excess_by_day"] + [None] * 4
        L.append(f"| {t} | {v['n']} | " + " | ".join("" if e[k] is None else f"{e[k]:+.2f}" for k in range(4)) + f" | {v['factor']} | {'yes' if v['measured'] else 'no (too few / no day-0 excess)'} |")
    return "\n".join(L) + "\n"


def load(root: Path, cfg: dict) -> dict:
    p = root / cfg["league"]["out_dir"] / "type_decay.json"
    return json.loads(p.read_text())["types"] if p.exists() else {}


def weight(decay: dict, typ: str, age_sessions: int) -> float:
    v = decay.get(typ)
    if not v or not v.get("measured") or age_sessions <= 0:
        return 1.0
    return float(v["factor"]) ** int(age_sessions)
