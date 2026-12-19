"""Direction BETA (emci 2026-12-19): show a real, honest up-probability for the next 5 sessions, label it Beta, and keep a live record.
Belief = each stock's own 5-session up-rate over the last ~2 years, shrunk toward the pooled rate of all names (the base rate), capped to 40-60%.
The model adds NOTHING today: the blind test of the direction head gave AUC 0.498, so its weight is 0 (model_adj = 0). The structure keeps a slot for it; a weight above 0 needs its own pre-registered trial.
Ledger: every belief is stored append-only (never edited) and graded when the 5th session after it closes (up = close 5 sessions later above the close it was made from).
Scoreboard compares with the base-rate guess and with 'always up', not just a coin, and the Beta tag drops only on the bar in docs/plans/driver-lab/DIRECTION-BETA-PREREG.md. Paper/display only, $0."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

HORIZON = 5
CAP = (0.40, 0.60)
LOOKBACK = 500            # sessions of own history (about 2 years)
SHRINK_M = 30             # prior strength, in independent (non-overlapping) 5-session windows
BAR = {"min_independent": 100, "min_weeks_for_bootstrap": 20, "boot": 2000, "seed": 20261219, "calib_slope": (0.5, 1.5)}


def _close(b: pd.DataFrame) -> pd.Series:
    c = b["adj_close"] if "adj_close" in b and b["adj_close"].notna().any() else b["close"]
    return pd.Series(c.to_numpy(float), index=pd.to_datetime(b["date"]))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def up_rates(bars: dict[str, pd.DataFrame], names: list[str], asof: pd.Timestamp | None = None) -> dict:
    """Own and pooled 5-session up-rates from windows that were fully closed by `asof`. Returns {pooled, per: {t: (rate, n_independent)}}."""
    per, ups, tot = {}, 0, 0
    for t in names:
        b = bars.get(t)
        if b is None or len(b) < HORIZON + 30:
            continue
        c = _close(b).dropna()
        if asof is not None:
            c = c[c.index <= asof]
        c = c.iloc[-(LOOKBACK + HORIZON):]
        r = (c.shift(-HORIZON) / c - 1.0).dropna()
        if len(r) < 30:
            continue
        u = int((r > 0).sum())
        per[t] = (u / len(r), max(1, len(r) // HORIZON), len(r))
        ups += u
        tot += len(r)
    pooled = ups / tot if tot else 0.5
    return {"pooled": pooled, "per": per, "n_windows": tot}


def beliefs(bars: dict[str, pd.DataFrame], names: list[str], asof: pd.Timestamp | None = None) -> dict:
    R = up_rates(bars, names, asof)
    P, out = R["pooled"], {}
    for t, (u, nind, _) in R["per"].items():
        p = (u * nind + SHRINK_M * P) / (nind + SHRINK_M)          # shrink the stock's own rate toward the pooled rate
        p = min(CAP[1], max(CAP[0], p))
        half = 1.64 * math.sqrt(p * (1 - p) / (nind + SHRINK_M))
        out[t] = {"p_up": round(p, 3), "lo": round(max(0.0, p - half), 3), "hi": round(min(1.0, p + half), 3), "base_rate": round(P, 3), "own_rate": round(u, 3), "model_adj": 0.0,
                  "n_independent": int(nind), "basis": "own 5-session up-rate over about 2 years, shrunk toward the all-stock rate, capped to 40-60%"}
    return {"by_ticker": out, "pooled": round(P, 4), "n_windows": R["n_windows"],
            "model_note": "The model adds 0 points: its blind test on 2025-26 scored AUC 0.498 (a coin). A model weight needs its own pre-registered trial."}


# ---------------- append-only ledger ----------------
COLS = ["ticker", "feature_date", "made_at", "p_up", "p_pool", "base_own", "lo", "hi", "y_up", "graded_at"]


def _file(root: Path) -> Path:
    return Path(root) / "store" / "belief" / "beliefs.parquet"


def record(root: Path, bel: dict, bars: dict[str, pd.DataFrame], made_at: str) -> int:
    """One row per stock per feature date (its last close). A row already stored is never replaced or edited. Returns rows added."""
    rows = []
    f = _file(root)
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=COLS)
    have = set(zip(old["ticker"], old["feature_date"].astype(str))) if len(old) else set()
    for t, v in bel["by_ticker"].items():
        b = bars.get(t)
        if b is None or not len(b):
            continue
        fd = str(pd.Timestamp(b["date"].max()).date())
        if (t, fd) in have:
            continue
        rows.append({"ticker": t, "feature_date": fd, "made_at": made_at, "p_up": v["p_up"], "p_pool": bel["pooled"], "base_own": v["own_rate"], "lo": v["lo"], "hi": v["hi"], "y_up": np.nan, "graded_at": ""})
    if not rows:
        return 0
    f.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([old, pd.DataFrame(rows)], ignore_index=True).to_parquet(f, index=False)
    return len(rows)


def grade(root: Path, bars: dict[str, pd.DataFrame], now: str) -> int:
    """Fill y_up (1 or 0) on rows whose 5th later session is now in the prices. Only y_up and graded_at change."""
    f = _file(root)
    if not f.exists():
        return 0
    g = pd.read_parquet(f)
    n = 0
    for i in g.index[g["y_up"].isna()]:
        b = bars.get(g.at[i, "ticker"])
        if b is None:
            continue
        c = _close(b).dropna()
        d = pd.Timestamp(g.at[i, "feature_date"])
        if d not in c.index:
            continue
        pos = c.index.get_loc(d)
        if pos + HORIZON < len(c):
            g.at[i, "y_up"] = 1.0 if c.iloc[pos + HORIZON] > c.iloc[pos] else 0.0
            g.at[i, "graded_at"] = now
            n += 1
    if n:
        g.to_parquet(f, index=False)
    return n


def scoreboard(root: Path) -> dict:
    """Graded count, hit rate, 'always up', Brier against 50/50 and against the base-rate guess, calibration, and the promotion bar. Beta stays until the bar is met."""
    f = _file(root)
    g = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=COLS)
    a = g[g["y_up"].notna()].copy() if len(g) else g
    out = {"made": int(len(g)), "graded": int(len(a)), "bar": {"independent_needed": BAR["min_independent"], "rule": "see DIRECTION-BETA-PREREG.md"}, "beta": True, "promoted": False}
    if not len(a):
        out.update({"independent": 0, "note": "No graded guesses yet. The first graded ones arrive 5 sessions after the first stored belief."})
        return out
    a["week"] = pd.to_datetime(a["feature_date"]).dt.strftime("%G-%V")
    indep = a.groupby(["ticker", "week"]).ngroup().nunique()          # stock-weeks: 5-session windows made on different days of one week overlap
    y = a["y_up"].to_numpy(float)
    p = a["p_up"].to_numpy(float)
    base = a["p_pool"].to_numpy(float)
    hit = int(((p >= 0.5) == (y == 1)).sum())
    up = int((y == 1).sum())
    out.update({"independent": int(indep), "hit": hit, "hit_rate": round(hit / len(a), 4), "hit_ci": [round(x, 3) for x in wilson(hit, len(a))],
                "always_up_rate": round(up / len(a), 4), "always_up_ci": [round(x, 3) for x in wilson(up, len(a))],
                "brier": round(float(np.mean((p - y) ** 2)), 5), "brier_coin": round(float(np.mean((0.5 - y) ** 2)), 5), "brier_base": round(float(np.mean((base - y) ** 2)), 5)})
    out["skill_vs_base"] = round(1 - out["brier"] / out["brier_base"], 5) if out["brier_base"] > 0 else None
    bins = []
    for lo, hi in ((0.4, 0.5), (0.5, 0.55), (0.55, 0.6), (0.6, 0.61)):
        m = (p >= lo) & (p < hi)
        if m.sum():
            bins.append({"said": f"{int(lo * 100)}-{int(min(hi, 0.6) * 100)}%", "n": int(m.sum()), "went_up": round(float(y[m].mean()), 3)})
    out["calibration"] = bins
    # promotion bar: enough independent windows AND Brier skill vs base rate above 0 with a weekly-block bootstrap lower bound above 0
    out["promotion"] = {"enough_windows": bool(indep >= BAR["min_independent"]), "skill_lower": None, "met": False}
    wk = a["week"].to_numpy()
    uw = np.unique(wk)
    if indep >= BAR["min_independent"] and len(uw) >= BAR["min_weeks_for_bootstrap"]:
        rng = np.random.default_rng(BAR["seed"])
        d_b = (base - y) ** 2 - (p - y) ** 2                        # positive = belief beat the base-rate guess
        idx = {w: np.where(wk == w)[0] for w in uw}
        s = [float(np.mean(d_b[np.concatenate([idx[w] for w in rng.choice(uw, len(uw))])])) for _ in range(BAR["boot"])]
        lo = float(np.percentile(s, 5))
        out["promotion"]["skill_lower"] = round(lo, 6)
        out["promotion"]["met"] = bool(lo > 0 and float(np.mean(d_b)) > 0)
    out["promoted"] = out["promotion"]["met"]
    out["beta"] = not out["promoted"]
    return out
