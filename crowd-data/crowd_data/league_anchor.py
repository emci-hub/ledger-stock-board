"""Anchor-day direction + headline-type study (ANCHOR-PREREG.md). Measurement only, stored data only, no model calls."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .event_objects import wilson


def settings(cfg: dict) -> dict:
    return cfg["league"]["anchor"]


def _bars(root: Path, t: str) -> pd.DataFrame | None:
    p = root / "store" / "stocks" / f"{t}.parquet"
    if not p.exists():
        return None
    d = pd.read_parquet(p)
    d = d.set_index(pd.to_datetime(d["date"])).sort_index()
    return d[~d.index.duplicated(keep="last")][["open", "high", "low", "close"]].astype(float)


def sign_dose(ev: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    s = settings(cfg)
    ev = ev.copy()
    sg = np.where(ev["tier"].isin(s["tiers_good"]), 1.0, np.where(ev["tier"].isin(s["tiers_bad"]), -1.0, np.nan))
    g = pd.to_numeric(ev["grade"], errors="coerce").fillna(float(s["default_grade"]))
    ev["sign"] = sg
    ev["dose"] = sg * g / 10.0
    ev["timing"] = np.where(pd.to_datetime(ev["day0"]) > pd.to_datetime(ev["filed"]), "after bell", "before/intraday")
    return ev


def add_tape(ev: pd.DataFrame, bars: dict) -> pd.DataFrame:
    rows = []
    for r in ev.itertuples():
        b = bars.get(r.ticker)
        out = dict(gap0=np.nan, intraday0=np.nan, close_loc0=np.nan, next_gap=np.nan)
        if b is not None and pd.Timestamp(r.day0) in b.index:
            i = b.index.get_loc(pd.Timestamp(r.day0))
            x = b.iloc[i]
            if i > 0:
                out["gap0"] = x["open"] / b["close"].iloc[i - 1] - 1
            out["intraday0"] = x["close"] / x["open"] - 1
            rng = x["high"] - x["low"]
            out["close_loc0"] = (x["close"] - x["low"]) / rng if rng > 0 else np.nan
            if i + 1 < len(b):
                out["next_gap"] = b["open"].iloc[i + 1] / x["close"] - 1
        rows.append(out)
    return pd.concat([ev.reset_index(drop=True), pd.DataFrame(rows)], axis=1)


def _third(v):
    return np.where(v < 1 / 3, "bottom", np.where(v > 2 / 3, "top", "middle"))


def _verdict(k, n, bar, cfg, alpha):
    s = settings(cfg)
    if n < int(s["min_n"]):
        return "THIN"
    lo, hi = wilson(k, n, z=_z(alpha))
    if lo > bar:
        return "GREEN"
    if hi < bar or k / n <= bar:
        return "RED"
    return "YELLOW"


def _z(alpha):
    from scipy.stats import norm
    return float(norm.ppf(1 - alpha / 2))


def direction(ev: pd.DataFrame, cfg: dict, slice_name: str = "2026") -> pd.DataFrame:
    s = settings(cfg)
    d = ev[ev["sign"].notna()]
    start = s["primary_start"] if slice_name == "2026" else s["race_start"]
    d = d[pd.to_datetime(d["day0"]) >= pd.Timestamp(start)]
    alpha = float(s["alpha"]) / int(s["targets"])
    tg = {
        "abnormal day-0 sign": np.sign(d["abn0"]),
        "gap sign": np.sign(d["gap0"]),
        "intraday sign": np.sign(d["intraday0"]),
        "close top vs bottom third": pd.Series(np.where(d["close_loc0"] > 2 / 3, 1.0, np.where(d["close_loc0"] < 1 / 3, -1.0, np.nan)), index=d.index),
        "next-day gap sign (after-bell only)": pd.Series(np.where(d["timing"] == "after bell", np.sign(d["next_gap"]), np.nan), index=d.index),
    }
    rows = []
    for name, t in tg.items():
        for tm in ("all", "after bell", "before/intraday"):
            m = t.notna() & (t != 0)
            if tm != "all":
                m &= d["timing"] == tm
            x, sg = t[m], d.loc[m, "sign"]
            n = len(x)
            k = int((x == sg).sum())
            maj = max((x > 0).mean(), (x < 0).mean(), 0.5) if n else 0.5
            lo, hi = wilson(k, n, z=_z(alpha)) if n else (np.nan, np.nan)
            rows.append({"slice": slice_name, "target": name, "timing": tm, "n": n, "hit": round(k / n, 3) if n else np.nan,
                         "bar": round(float(maj), 3), "lo": round(lo, 3), "hi": round(hi, 3),
                         "verdict": _verdict(k, n, maj, cfg, alpha) if n else "THIN"})
    return pd.DataFrame(rows)


def headline_types(ev: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    s = settings(cfg)
    d = ev[pd.to_datetime(ev["day0"]) >= pd.Timestamp(s["race_start"])]
    rows = []
    for (cat, tier), g in d.groupby(["category", "tier"]):
        n = len(g)
        sg = np.sign(g["abn0"])
        ft = np.sign(g["fwd_1_5"])
        cont = ((sg == ft) & (sg != 0)).sum() / max(int(((sg != 0) & (ft != 0)).sum()), 1)
        rows.append({"category": cat, "tier": tier, "n": n, "mean_x0": round(g["x0"].mean(), 2), "mean_abs_x0": round(g["x0"].abs().mean(), 2),
                     "close_loc": round(g["close_loc0"].mean(), 2), "follow_through": round(float(cont), 2),
                     "pre_drift": round(g["pre_drift"].mean(), 3), "thin": n < int(s["min_n_type"])})
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)


def stacking(ev: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    s = settings(cfg)
    w = int(s["stack_window"])
    d = ev[ev["sign"].notna() & ev["x0"].notna()].copy()
    d["day0"] = pd.to_datetime(d["day0"])
    kind = []
    for r in d.itertuples():
        near = d[(d["ticker"] == r.ticker) & (d["accession"] != r.accession) & ((d["day0"] - r.day0).abs() <= pd.Timedelta(days=w * 7 // 5 + 1))]
        if near.empty:
            kind.append("single")
        elif (near["sign"] == r.sign).all():
            kind.append("stacked same direction")
        else:
            kind.append("stacked mixed")
    d["kind"] = kind
    d["signed_x0"] = d["x0"] * d["sign"]
    rows = []
    for k, g in d.groupby("kind"):
        rows.append({"kind": k, "n": len(g), "mean_signed_x0": round(g["signed_x0"].mean(), 2), "mean_dose": round(g["dose"].abs().mean(), 2),
                     "per_dose": round(g["signed_x0"].mean() / max(g["dose"].abs().mean(), 1e-9), 2)})
    return pd.DataFrame(rows)


def coverage(root: Path, ev: pd.DataFrame, bars: dict, cfg: dict) -> dict:
    s = settings(cfg)
    start = pd.Timestamp(s["primary_start"])
    anchors = {}
    for r in ev.itertuples():
        anchors.setdefault(r.ticker, set()).add(pd.Timestamp(r.day0))
    for t in list(bars):
        p = root / "store" / "earnings" / f"{t}.parquet"
        if p.exists():
            e = pd.read_parquet(p)
            col = next((c for c in ("date", "report_date", "earnings_date") if c in e), None)
            if col:
                anchors.setdefault(t, set()).update(pd.to_datetime(e[col]))
    big = hit = 0
    spy = bars.get("SPY")
    for t, b in bars.items():
        if t == "SPY":
            continue
        r = b["close"].pct_change()
        if spy is not None:
            r = r - spy["close"].pct_change().reindex(r.index)
        base = r[:start].abs().tail(250).median()
        if not np.isfinite(base) or base == 0:
            continue
        days = r[start:][r[start:].abs() >= float(s["big_x"]) * base * 1.4826]
        for d in days.index:
            big += 1
            if any(abs((d - a).days) <= 1 for a in anchors.get(t, ())):
                hit += 1
    talk = len(list((root / "store" / "talk" / "finnhub_news").glob("*"))) if (root / "store" / "talk" / "finnhub_news").exists() else 0
    return {"big_move_days_2026": big, "within_1_session_of_stored_anchor": hit,
            "share": round(hit / big, 3) if big else np.nan, "finnhub_news_files": talk}


def run(root: Path, cfg: dict) -> dict:
    ev = pd.read_parquet(root / "store" / "driver_lab" / "events" / "event_objects.parquet")
    bars = {t: b for t in set(ev["ticker"]) | {"SPY"} if (b := _bars(root, t)) is not None}
    ev = add_tape(sign_dose(ev, cfg), bars)
    return {"events": ev, "direction": pd.concat([direction(ev, cfg, "2026"), direction(ev, cfg, "ai_race")]),
            "types": headline_types(ev, cfg), "stacking": stacking(ev, cfg), "coverage": coverage(root, ev, bars, cfg)}


def report_md(res: dict) -> str:
    f = lambda d: "```\n" + d.to_string(index=False) + "\n```"
    return "\n".join(["# Anchor-day direction + headline types (measurement only)", "", "## (b) Anchor-day direction", f(res["direction"]), "",
                      "## (c) Headline-type averages (n beside every average)", f(res["types"]), "", "## Stacking", f(res["stacking"]), "",
                      "## Coverage", str(res["coverage"]), ""])
