"""Blind both-doors calibration (BLIND-PREREG Amendment 1, frozen 2026-12-15 before any result). MEASUREMENT ONLY.
For every dated event class (earnings, 8-K results / deals / leader changes / distress / other) the app states, BEFORE the event lands, a chance that the market-adjusted
landing-day move is up (good door) or down (bad door) plus the expected move each way, using only earlier events of the same class (all names pooled). The stated chance is then
pulled toward 50/50 by a factor k fitted ONLY on earlier scored events. Each event is graded when it lands. A class with too few scored events says so and gets no verdict."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import event_decay as ED
from . import league_anchor as LA
from . import league_timeline as TL


def settings(cfg: dict) -> dict:
    return cfg["league"]["blind_doors"]


def load_events(root: Path, cfg: dict, bars: dict) -> pd.DataFrame:
    """One row per dated event: class, ticker, landing (first session the event is public at the open), move (% market-adjusted close-to-close on that session)."""
    B = settings(cfg)
    spy = bars.get("SPY")
    rows = []
    if spy is None:
        return pd.DataFrame(columns=["cls", "ticker", "landing", "move"])
    for t, b in bars.items():
        if t == "SPY":
            continue
        for cls, c in B["classes"].items():
            if c["source"] == "earnings":
                e = TL.earnings_days(root, t, bars, 10**6)
                rows += [{"cls": cls, "ticker": t, "landing": r.landing, "move": r.move} for r in e.itertuples()]
        fp = root / "store" / "filings" / f"{t}.parquet"
        if fp.exists():
            f = pd.read_parquet(fp)
            f = f[f["form"].astype(str).str.upper().str.startswith("8-K")]
            for r in f.itertuples(index=False):
                codes = {x.strip() for x in str(r.items or "").split(",") if x.strip()}
                hit = [cls for cls, c in B["classes"].items() if c["source"] == "items" and codes & set(c["items"])]
                if not hit:
                    continue
                i = ED._known_at_open(b.index, r.accepted, r.filed, tuple(B["open_hm"]))
                if i is None or i == 0:
                    continue
                m = TL._ex(b, spy, "close", "close", i - 1, i)
                rows += [{"cls": c, "ticker": t, "landing": b.index[i], "move": m} for c in hit]
    d = pd.DataFrame(rows, columns=["cls", "ticker", "landing", "move"])
    return d.dropna(subset=["move"]).drop_duplicates(["cls", "ticker", "landing"]).sort_values("landing").reset_index(drop=True)


def walk_forward(ev: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Scored events with the doors stated from strictly earlier same-class events, and k fitted only on strictly earlier scored events."""
    B = settings(cfg)
    ev = ev.sort_values("landing").reset_index(drop=True)
    start = pd.Timestamp(B["start"])
    out, hist_x, hist_y, hist_day = [], [], [], []
    for r in ev.itertuples(index=False):
        if r.landing < start:
            continue
        prior = ev[(ev["cls"] == r.cls) & (ev["landing"] < r.landing)]["move"]
        if len(prior) < int(B["min_prior"]):
            continue
        up, dn = prior[prior > 0], prior[prior < 0]
        p = len(up) / len(prior)
        hd = np.array(hist_day, dtype="datetime64[ns]")
        sel = hd < np.datetime64(r.landing) if len(hd) else np.array([], dtype=bool)
        if sel.sum() >= int(B["k_min_rows"]):
            x, y = np.array(hist_x)[sel], np.array(hist_y)[sel]
            den = float((x ** 2).sum())
            k = float(np.clip((x * y).sum() / den, 0, 1)) if den > 0 else float(B["k_default"])
        else:
            k = float(B["k_default"])
        good = float(r.move > 0)
        out.append({"cls": r.cls, "ticker": r.ticker, "landing": r.landing, "p_raw": p, "p_door": 0.5 + k * (p - 0.5), "k": k, "good": good, "move": r.move,
                    "up_move": float(up.mean()) if len(up) else np.nan, "dn_move": float(dn.mean()) if len(dn) else np.nan,
                    "p25": float(prior.quantile(.25)), "p75": float(prior.quantile(.75)), "n_prior": int(len(prior))})
        hist_x.append(p - 0.5)
        hist_y.append(good - 0.5)
        hist_day.append(np.datetime64(r.landing))
    return pd.DataFrame(out)


def _boot_lo(diff: np.ndarray, weeks: np.ndarray, reps: int, seed: int) -> float:
    ids = np.unique(weeks)
    rng = np.random.default_rng(seed)
    by = {w: diff[weeks == w] for w in ids}
    means = []
    for _ in range(reps):
        pick = rng.choice(ids, size=len(ids), replace=True)
        v = np.concatenate([by[w] for w in pick])
        means.append(v.mean())
    return float(np.percentile(means, 5))


def score(res: pd.DataFrame, cfg: dict) -> dict:
    """Per class and pooled: Brier of the stated door vs a coin (0.25), reliability, expected-move error, middle-half coverage. Verdict only with min_n scored events."""
    B = settings(cfg)
    rows = []
    groups = [("ALL", res)] + [(c, g) for c, g in res.groupby("cls")] if len(res) else []
    for name, g in groups:
        n = int(len(g))
        row = {"cls": name, "n": n}
        if n < int(B["min_n"]):
            row["verdict"] = "too few, no verdict"
            rows.append(row)
            continue
        bd = (g["p_door"] - g["good"]) ** 2
        br = (g["p_raw"] - g["good"]) ** 2
        diff = (0.25 - bd).to_numpy()
        lo = _boot_lo(diff, g["landing"].dt.strftime("%G-%V").to_numpy(), int(B["bootstrap"]["reps"]), int(B["bootstrap"]["seed"]))
        est = np.where(g["move"] > 0, g["up_move"], g["dn_move"])
        row.update({"brier_door": float(bd.mean()), "brier_raw": float(br.mean()), "brier_coin": 0.25, "skill_vs_coin": float(diff.mean() / 0.25), "skill_lo90": lo / 0.25,
                    "mean_k": float(g["k"].mean()), "up_share": float(g["good"].mean()), "move_err_pct": float(np.nanmean(np.abs(g["move"] - est))),
                    "naive_err_pct": float(np.nanmean(np.abs(g["move"] - g["move"].abs().mean() * np.sign(g["move"])))),
                    "inside_middle_half": float(((g["move"] >= g["p25"]) & (g["move"] <= g["p75"])).mean())})
        row["verdict"] = "GREEN" if lo > 0 else "YELLOW" if diff.mean() > 0 else "RED"
        if name == "ALL":
            b = pd.cut(g["p_door"], B["buckets"], include_lowest=True)
            rel = g.assign(b=b).groupby("b", observed=True).agg(cases=("good", "size"), stated=("p_door", "mean"), realized=("good", "mean")).reset_index()
            rel["b"] = rel["b"].astype(str)
            row["reliability"] = rel.to_dict("records")
        rows.append(row)
    return {"rows": rows, "n": int(len(res))}


def run(root: Path, cfg: dict, bars: dict | None = None) -> dict:
    tickers = [p.stem for p in (root / "store" / "stocks").glob("*.parquet")]
    bars = bars or {t: b for t in tickers if (b := LA._bars(root, t)) is not None}
    ev = load_events(root, cfg, bars)
    res = walk_forward(ev, cfg)
    sc = score(res, cfg)
    sc["events_loaded"] = int(len(ev))
    sc["res"] = res
    sc["md"] = report_md(sc, cfg)
    return sc


def _f(x, d=3):
    return "n/a" if x is None or x != x else f"{x:+.{d}f}"


def report_md(sc: dict, cfg: dict) -> str:
    B = settings(cfg)
    out = [f"# Blind both-doors calibration (from {B['start']}), measurement only", "",
           f"Events loaded: {sc.get('events_loaded', 0)}. Scored (doors stated from strictly earlier same-class events, k fitted on strictly earlier scored events): {sc['n']}.", "",
           "| class | n | verdict | skill vs coin | lower 90% | k | up share | move err % | naive err % | middle-half hit |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in sc["rows"]:
        if "brier_door" not in r:
            out.append(f"| {r['cls']} | {r['n']} | {r['verdict']} | | | | | | | |")
        else:
            out.append(f"| {r['cls']} | {r['n']} | {r['verdict']} | {_f(r['skill_vs_coin'])} | {_f(r['skill_lo90'])} | {r['mean_k']:.2f} | {r['up_share']:.0%} | {r['move_err_pct']:.2f} | {r['naive_err_pct']:.2f} | {r['inside_middle_half']:.0%} |")
    allr = next((r for r in sc["rows"] if r["cls"] == "ALL" and "reliability" in r), None)
    if allr:
        out += ["", "## Reliability (all classes): stated door chance vs how often it happened", "", "| bucket | cases | stated | realized |", "|---|---|---|---|"]
        out += [f"| {x['b']} | {x['cases']} | {x['stated']:.2f} | {x['realized']:.2f} |" for x in allr["reliability"]]
    out += ["", "Skill vs coin = 1 - Brier/0.25 on the stated door chance. Doors stay 50/50-leaning until a class earns GREEN. Measurement only: nothing is wired from this."]
    return "\n".join(out)
