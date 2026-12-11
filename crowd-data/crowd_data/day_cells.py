"""One ticker-day cell table (emci 2026-12-11: "no separate silos"). Every factor is a column; the model (trial 4) reads only from this table.
This module adds the factors the timeline dataset did not carry (company layer, size, jumpiness, run-up, beta, key-person, graph spillover, chain step,
similar-case cone median) and audits every factor: linked yes/no, coverage of AI-race ticker-days, source, colour, join made or why parked."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import magnitude as MG
from .case_paths import layer_of


def extras(t: str, day: pd.DataFrame, cfg: dict, root: Path, smh: pd.Series | None, spill: pd.Series | None, chain: pd.DataFrame | None,
           cone: pd.DataFrame | None) -> pd.DataFrame:
    """Per-ticker factor columns aligned to the ticker's dates. Raw values stay NaN where unknown (the model adds the flag)."""
    C = cfg["driver_lab"]["timeline_model"]["cells"]
    n = len(day)
    dates = pd.DatetimeIndex(day["date"])
    abn = day["abn"].to_numpy(dtype="float64")
    out = pd.DataFrame({"date": dates})
    sh = MG.shares_series(root, t, dates)
    px = day["adj_close"].to_numpy(dtype="float64")
    cap = sh.to_numpy() * px / 1e9                      # $B; adjusted prices x filed shares = a close estimate (YELLOW)
    out["mcap_usd_b"] = cap
    out["log_mcap"] = np.where(np.isfinite(cap) & (cap > 0), np.log10(np.where(cap > 0, cap, 1.0)), np.nan)
    s = pd.Series(abn)
    pv = s.shift(1).rolling(C["prevol_days"], min_periods=10).std()
    mo = s.shift(1).rolling(C["momentum_days"], min_periods=10).sum()
    out["prevol20"], out["momentum20"] = pv.to_numpy(), mo.to_numpy()
    ret = pd.Series(day["ret"].to_numpy(dtype="float64"))
    sm = pd.Series(day["date"].map(smh).to_numpy(dtype="float64")) if smh is not None else pd.Series(np.nan, index=range(n))
    cov = ret.shift(1).rolling(C["beta_days"], min_periods=60).cov(sm.shift(1))
    var = sm.shift(1).rolling(C["beta_days"], min_periods=60).var()
    out["beta_smh"] = (cov / var).to_numpy()
    mcfg = cfg["driver_lab"]["magnitude"]
    out["founder_led"] = float(t in set(mcfg["key_person"]["founder_led"]))
    out["layer"] = layer_of(t, cfg)
    out["spill"] = spill.reindex(dates).to_numpy() if spill is not None and len(spill) else np.nan
    cs = np.full(n, np.nan)
    cr = np.full(n, np.nan)
    if chain is not None and len(chain):
        h = C["chain_horizon_sessions"]
        for r in chain[chain["ticker"] == t].itertuples():
            i0 = dates.searchsorted(pd.Timestamp(r.day0))
            for k in range(h):
                j = i0 + k
                if j < n and (np.isnan(cr[j]) or k < cr[j]):
                    cr[j], cs[j] = k, float(r.step_no)
    out["chain_step"], out["chain_recent"] = cs, cr
    cp = np.full(n, np.nan)
    if cone is not None and len(cone):
        for r in cone[cone["ticker"] == t].itertuples():
            i0 = dates.searchsorted(pd.Timestamp(r.day0))
            for k in range(C["cone_hold_sessions"]):
                if i0 + k < n:
                    cp[i0 + k] = r.cone_p50_d5
    out["cone_p50_d5"] = cp
    return out


def cone_medians(paths: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Per event: median day-5 move of similar CLOSED cases (same pool, tier, era, other companies, 20-day path closed before this event); 5+ cases or NaN."""
    from .case_paths import settings as CPS
    C = CPS(cfg)
    rows = []
    if paths is None or paths.empty:
        return pd.DataFrame(columns=["ticker", "day0", "cone_p50_d5"])
    gap = pd.Timedelta(days=int(C["post_days"] * 1.5) + 2)
    for _, g in paths.groupby(["pool", "tier", "era"]):
        d0 = g["day0"].to_numpy()
        d5 = g["day5_pct"].to_numpy(dtype="float64")
        tk = g["ticker"].to_numpy()
        for r in g.itertuples():
            m = (d0 + gap < np.datetime64(r.day0)) & (tk != r.ticker)
            rows.append({"ticker": r.ticker, "day0": r.day0, "cone_p50_d5": float(np.median(d5[m])) if m.sum() >= C["cone_min_cases"] else np.nan})
    return pd.DataFrame(rows)


def chain_table(lh: pd.DataFrame | None, ex: pd.DataFrame | None) -> pd.DataFrame:
    """Legal-ladder steps (1-5) and leader exits (6 = CEO/CFO surprise exit) as dated chain steps per ticker."""
    parts = []
    if lh is not None and len(lh):
        parts.append(pd.DataFrame({"ticker": lh["ticker"], "day0": lh["day0"], "step_no": lh["step"].astype(str).str.extract(r"^(\d)")[0].astype(float)}))
    if ex is not None and len(ex):
        e = ex[ex["kind"] == "SURPRISE"] if "kind" in ex else ex
        parts.append(pd.DataFrame({"ticker": e["ticker"], "day0": e["day0"], "step_no": 6.0}))
    return pd.concat(parts, ignore_index=True).dropna() if parts else pd.DataFrame(columns=["ticker", "day0", "step_no"])


# ---- the integration audit ----------------------------------------------------------------------------------------------------------
# (factor, columns that carry it, how 'known' is judged on a ticker-day, source, join made in this PR / why parked)
FACTORS = [
    ("Dose: good / bad / mix / quiet", ["good_p", "bad_p", "net_dose"], lambda d: d["good_p"].notna(), "reader labels + rule-based good side", "already joined (trial 1); mix = both sides on, quiet = both off"),
    ("Category and grade", [], lambda d: d["good_p"].notna(), "reader pools (one decaying pressure per pool), grade scales the dose", "already joined as per-pool pressure columns"),
    ("Paper vs talk", ["talk_n", "talk_only", "talk_missing"], lambda d: d["talk_missing"] == 0, "Finnhub headlines (free key, ~1 year)", "columns joined (trial 3 slot); empty until the Finnhub key is set"),
    ("Novelty (first vs repeat)", ["novelty_first"], lambda d: d["novelty_first"].notna(), "reader tags", "already joined (trial 2)"),
    ("Decay, stacking, saturation", ["good_p", "bad_p"], lambda d: d["good_p"].notna(), "measured pool decay, 0.56 stacking, cap", "built into the pressure columns"),
    ("Anchor distance (earnings)", ["to_next_earn", "since_last"], lambda d: d["to_next_earn"] < 30, "earnings store + 8-K 2.02", "already joined; known only within 30 sessions of a stored report date"),
    ("Chain step (legal ladder, leader exit)", ["chain_step", "chain_recent"], lambda d: d["chain_recent"].notna(), "8-K text rules (story chains)", "JOINED in this PR (new columns from the story tables)"),
    ("Mood: crowd / analyst / sentiment", ["buy_pct", "reco_missing"], lambda d: d["reco_missing"] == 0, "Finnhub recommendation trends; ApeWisdom forward-only; MarketAux and StockTwits parked", "analyst Buy % joined; crowd and sentiment parked (no free source)"),
    ("IV percentile / fear", ["iv_pct", "iv_missing", "iv_runup"], lambda d: d["iv_missing"] == 0, "our option store", "already joined"),
    ("Put/call tilt", ["pcr", "pcr_missing"], lambda d: d["pcr_missing"] == 0, "stored option volumes", "already joined; stored rows carry no volume, so empty"),
    ("Volume / attention", ["volume_x", "filing_burst"], lambda d: d["vol_have"] == 1, "stored prices, SEC filing dates", "already joined"),
    ("Earnings surprise (counted once)", ["surprise", "surprise_missing"], lambda d: d["surprise_missing"] == 0, "earnings store", "already joined"),
    ("Sector / macro regime", ["semis_up", "rel20", "storm"], lambda d: d["semis_up"].ne(0.5), "SMH/SPY prices, dated regime blocks", "already joined"),
    ("Company layer", [], lambda d: d["layer"].notna() & (d["layer"] != "unavailable"), "AI Complex Map (hand-mapped)", "JOINED in this PR (layer dummies)"),
    ("Company size (market cap)", ["log_mcap", "size_missing"], lambda d: d["log_mcap"].notna(), "SEC cover-page shares x price", "JOINED in this PR (point-in-time)"),
    ("Jumpiness (pre-event volatility)", ["prevol20"], lambda d: d["prevol20"].notna(), "stored prices", "JOINED in this PR"),
    ("Run-up (momentum into the day)", ["momentum20"], lambda d: d["momentum20"].notna(), "stored prices", "JOINED in this PR"),
    ("Beta to SMH", ["beta_smh"], lambda d: d["beta_smh"].notna(), "stored prices", "JOINED in this PR"),
    ("Key-person (founder-led)", ["founder_led"], lambda d: d["founder_led"].notna(), "hand-mapped list in config (not source-verified)", "JOINED in this PR; hand-mapped = never green"),
    ("Valuation (P/S, P/E)", [], lambda d: pd.Series(False, index=d.index), "needs trailing-12-month XBRL", "PARKED: 3 more XBRL concepts and quarter stitching, next round"),
    ("Relationship edges: direction, size, lag, capture", ["spill"], lambda d: d["spill"].notna(), "graph v1 measured from price history (sourced edges only)", "JOINED in this PR (edge capture is inside the spillover column)"),
    ("Spillover propagation (dose x capture x decay)", ["spill"], lambda d: d["spill"].notna(), "graph v1", "JOINED in this PR (follower-day column + heatmap layer)"),
    ("Projection cone (similar closed cases)", ["cone_p50_d5"], lambda d: d["cone_p50_d5"].notna(), "case paths (closed cases only)", "JOINED in this PR as the cone median on event days (held 5 sessions); thin by design"),
    ("Signal vs options", [], lambda d: pd.Series(False, index=d.index), "paper tickets (cell odds + implied move)", "NOT an input by design: it is computed FROM these cells; feeding it back would double count. Same event key, shown beside the cone."),
]


def audit(df: pd.DataFrame, model_inputs: set[str], cfg: dict) -> list[dict]:
    """df = the AI-race ticker-day cell table. linked = the factor's columns are all inputs of the cell model (trial 4)."""
    d = df.copy()
    rows = []
    for name, cols, known, source, join in FACTORS:
        cov = float(known(d).mean()) if len(d) else 0.0
        linked = bool(cols) and all(c in model_inputs for c in cols)
        if name == "Company layer":
            linked = any(c.startswith("layer_") and c in model_inputs for c in d.columns) or "layer_dummies" in str(model_inputs)
        if name == "Category and grade":
            linked = any(c.startswith("p_") for c in d.columns)
        if name == "Mood: crowd / analyst / sentiment":
            linked = "buy_pct" in model_inputs
        hand = "hand-mapped" in source or "hand-mapped" in join
        if "PARKED" in join or "NOT an input" in join:
            rt = "red"
        elif not linked:
            rt = "red"
        elif cov >= 0.8 and not hand and "SEC cover-page" not in source:
            rt = "green"
        elif cov >= 0.2 or hand or "SEC cover-page" in source:
            rt = "yellow" if cov >= 0.2 else "red"
        else:
            rt = "red"
        rows.append({"factor": name, "linked": linked, "coverage": round(cov, 3), "source": source, "rating": rt, "join": join, "columns": cols})
    return rows
