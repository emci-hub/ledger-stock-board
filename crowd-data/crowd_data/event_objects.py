"""Event objects, pooled cells, counted odds and the matcher (unified app, emci 2026-12-11).

Everything here is COUNTED from stored data, nothing is trained and no AI is called:
  reader label (CONFIRMED / WATCH) -> Day 0 (first session that opens after the filing is public) -> that day's abnormal
  move vs SPY (in x-normal units on the ticker's quiet baseline), the days after, the drift before, IV ratio when
  option quotes exist.
Pooled cells (config `driver_lab.event_objects.pools`, written BEFORE any result) = pool x reader tier. Odds are
printed only where n >= `min_n_odds`; thinner cells say "too few cases (n=..)". Matching only uses events whose
outcome window had closed before the new event's Day 0 (no look-ahead).

    python crowd-data/driver_lab.py event-objects   (dial driver_lab.event_objects.enabled)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import event_decay as ED
from .regimes import settings as reg_settings

COLS = ["ticker", "accession", "tier", "category", "pool", "era", "grade", "filed", "day0", "i", "abn0", "x0", "fwd_1_5",
        "fwd_6_20", "pre_drift", "iv_ratio0", "iv0", "base", "fwd_z", "evidence", "label", "current_version"]


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["event_objects"]


def pool_of(category, cfg: dict) -> str:
    for name, cats in settings(cfg)["pools"].items():
        if category in cats:
            return name
    return settings(cfg).get("pool_other", "OTHER")


def era_of(day, cfg: dict) -> str:
    """ai_race = on/after race_start (primary, magnitude); pre_race = kept but demoted, never silently pooled."""
    return "ai_race" if pd.Timestamp(day) >= pd.Timestamp(settings(cfg)["race_start"]) else "pre_race"


def build(reader: pd.DataFrame, frame: pd.DataFrame, base_move: float, filings: pd.DataFrame | None,
          cfg: dict, ticker: str) -> pd.DataFrame:
    """reader = reader_feed rows for ONE ticker. frame = date, abn (stock - SPY daily %), iv_atm (optional)."""
    S = settings(cfg)
    days = pd.DatetimeIndex(pd.to_datetime(frame["date"]))
    abn = frame["abn"].to_numpy(dtype="float64")
    iv = frame["iv_atm"].to_numpy(dtype="float64") if "iv_atm" in frame else np.full(len(frame), np.nan)
    hm = tuple(int(x) for x in reg_settings(cfg)["market_open_et"].split(":"))
    acc_time = {}
    if filings is not None and len(filings) and "accepted" in filings:
        acc_time = dict(zip(filings["accession"].astype(str), filings["accepted"]))
    rows = []
    for r in reader.itertuples(index=False):
        own = getattr(r, "accepted", None)
        i = ED._known_at_open(days, own if own is not None and pd.notna(own) else acc_time.get(str(r.accession)), r.day0, hm)
        if i is None:
            continue
        a0 = abn[i]
        pre = abn[max(i - 5, 0):i]
        post = abn[i + 1:i + 6]
        late = abn[i + 6:i + 21]
        b0 = iv[max(i - 10, 0):max(i - 1, 0)]
        base_iv = float(np.nanmean(b0)) if len(b0) and np.isfinite(b0).any() else np.nan
        rows.append({
            "ticker": ticker, "accession": r.accession, "tier": r.tier, "category": r.category,
            "pool": pool_of(r.category, cfg), "era": era_of(days[i], cfg), "grade": r.grade, "filed": r.day0, "day0": days[i], "i": i,
            "abn0": a0 if np.isfinite(a0) else np.nan,
            "x0": a0 / base_move if np.isfinite(a0) and base_move and base_move > 0 else np.nan,
            "fwd_1_5": float(np.nansum(post)) if len(post) == 5 and np.isfinite(post).all() else np.nan,   # full window or unknown
            "fwd_6_20": float(np.nansum(late)) if len(late) == 15 and np.isfinite(late).all() else np.nan,
            "pre_drift": float(np.nansum(pre)) if len(pre) == 5 and np.isfinite(pre).all() else np.nan,
            "iv0": iv[i] if np.isfinite(iv[i]) else np.nan, "base": base_move,
            "fwd_z": (float(np.nansum(post)) / (base_move * np.sqrt(5))) if len(post) == 5 and np.isfinite(post).all() and base_move and base_move > 0 else np.nan,
            "iv_ratio0": iv[i] / base_iv if np.isfinite(iv[i]) and np.isfinite(base_iv) and base_iv > 0 else np.nan,
            "evidence": getattr(r, "reason", None), "label": r.label,
            "current_version": bool(getattr(r, "current_version", True))})
    return pd.DataFrame(rows, columns=COLS)


def tiers_of(pool: str) -> tuple[str, ...]:
    return ("good",) if pool.startswith("GOOD") else ("confirmed", "watch")


def day_types(objs: pd.DataFrame, cfg: dict, col: str = "fwd_1_5") -> pd.DataFrame:
    """Per ticker-day: good only / bad only / mixed (a good and a bad item on the same Day 0). One row per ticker-day
    (the 5-day outcome is the same for every event on that day). Odds only at n >= min_n_odds, as for cells."""
    need = int(settings(cfg)["min_n_odds"])
    if objs.empty:
        return pd.DataFrame(columns=["era", "day_type", "days", "with_outcome", "earns_odds", "p_up", "p_down", "band_lo", "band_hi", "median_move", "note"])
    cur = objs["current_version"].fillna(True).astype(bool) if "current_version" in objs else True
    o = objs[cur] if not settings(cfg).get("count_older_toward_odds") else objs
    g = o.assign(side=np.where(o["tier"] == "good", "good", "bad")).groupby(["ticker", "day0", "era"]).agg(
        sides=("side", lambda s: "mixed" if len(set(s)) > 1 else s.iloc[0]), fwd=(col, "first")).reset_index()
    rows = []
    for era in ("ai_race", "pre_race"):
        for dt in ("good", "bad", "mixed"):
            d = g[(g["era"] == era) & (g["sides"] == dt)]
            m = d[d["fwd"].notna()]
            n = len(m)
            row = {"era": era, "day_type": dt, "days": len(d), "with_outcome": n, "earns_odds": n >= need,
                   "median_move": round(float(m["fwd"].median()), 2) if n else np.nan}
            if n >= need:
                up = int((m["fwd"] > 0).sum())
                lo, hi = wilson(up, n)
                row.update({"p_up": round(up / n, 3), "p_down": round(1 - up / n, 3), "band_lo": round(lo, 3), "band_hi": round(hi, 3), "note": ""})
            else:
                row["note"] = f"too few cases (n={n}, need {need})"
            rows.append(row)
    return pd.DataFrame(rows)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def cells(objs: pd.DataFrame, cfg: dict, col: str = "fwd_1_5") -> pd.DataFrame:
    """One row per pool x tier: counts always; odds / medians only where n >= min_n_odds (else 'too few cases')."""
    S = settings(cfg)
    need = int(S["min_n_odds"])
    rows = []
    pools = list(S["pools"]) + [S.get("pool_other", "OTHER")]
    for era in ("ai_race", "pre_race"):
      for pool in pools:
        for tier in tiers_of(pool):
            d = objs[(objs["pool"] == pool) & (objs["tier"] == tier) & (objs["era"] == era)]
            cur = d["current_version"].fillna(True).astype(bool) if "current_version" in d else pd.Series(True, index=d.index)
            counted = d if S.get("count_older_toward_odds") else d[cur]       # older-reader rows only count if config says so
            m = counted[counted[col].notna()]
            n = len(m)
            shown = d[d[col].notna()]                                          # descriptive median uses every row, labelled n
            row = {"era": era, "pool": pool, "tier": tier, "events": len(d), "events_current_reader": int(cur.sum()),
                   "events_older_reader": int((~cur).sum()), "with_outcome": n, "earns_odds": n >= need,
                   "median_move": round(float(shown[col].median()), 2) if len(shown) else np.nan, "median_n": len(shown),
                   "median_x0": round(float(shown["x0"].median()), 2) if shown["x0"].notna().any() else np.nan}
            if n >= need:
                up = int((m[col] > 0).sum())
                lo, hi = wilson(up, n)
                row.update({"p_up": round(up / n, 3), "p_down": round(1 - up / n, 3), "band_lo": round(lo, 3),
                            "band_hi": round(hi, 3), "note": ""})
            else:
                row.update({"note": f"too few cases (n={n}, need {need})"})
            rows.append(row)
    out = pd.DataFrame(rows)
    return _shrink(out, objs, cfg, col)


def _shrink(cells_df: pd.DataFrame, objs: pd.DataFrame, cfg: dict, col: str) -> pd.DataFrame:
    """A thin cell keeps its own n and 'too few cases', and ALSO shows a pooled estimate that borrows prior_strength cases
    from its tier-wide parent (same era and tier, every pool). Labelled as a pooled estimate; never shown as the cell's own odds."""
    S = settings(cfg)
    m, need = float(S["prior_strength"]), int(S["min_n_odds"])
    parent = {}
    for era in ("ai_race", "pre_race"):
        for tier in ("confirmed", "watch", "good"):
            d = objs[(objs["era"] == era) & (objs["tier"] == tier)]
            cur = d["current_version"].fillna(True).astype(bool) if "current_version" in d else pd.Series(True, index=d.index)
            d = d if S.get("count_older_toward_odds") else d[cur]
            d = d[d[col].notna()]
            parent[(era, tier)] = (len(d), float((d[col] > 0).mean()) if len(d) else np.nan)
    pe_p, pe_lo, pe_hi, pe_n = [], [], [], []
    for r in cells_df.itertuples():
        pn, pp = parent[(r.era, r.tier)]
        if r.earns_odds or pn < need or not np.isfinite(pp):
            pe_p.append(np.nan); pe_lo.append(np.nan); pe_hi.append(np.nan); pe_n.append(pn)
            continue
        own = objs[(objs["pool"] == r.pool) & (objs["tier"] == r.tier) & (objs["era"] == r.era) & objs[col].notna()]
        if not S.get("count_older_toward_odds") and "current_version" in own:   # same rows the cell's n counts
            own = own[own["current_version"].fillna(True).astype(bool)]
        n = len(own)
        own_up = int((own[col] > 0).sum()) if n else 0
        k, nn = own_up + pp * m, n + m
        lo, hi = wilson(int(round(k)), int(round(nn)))
        pe_p.append(round(k / nn, 3)); pe_lo.append(round(lo, 3)); pe_hi.append(round(hi, 3)); pe_n.append(pn)
    cells_df["pooled_estimate_p_up"], cells_df["pooled_estimate_lo"] = pe_p, pe_lo
    cells_df["pooled_estimate_hi"], cells_df["parent_n"] = pe_hi, pe_n
    return cells_df


def similar(event: pd.Series, objs: pd.DataFrame, cfg: dict, top: int = 5) -> pd.DataFrame:
    """Past events in the same pool and tier, any company, whose 5-day outcome had closed before this Day 0."""
    d = objs[(objs["pool"] == event["pool"]) & (objs["tier"] == event["tier"]) & (objs["era"] == event["era"])
             & (objs["accession"] != event["accession"])]
    d = d[d["fwd_1_5"].notna() & (pd.to_datetime(d["day0"]) + pd.Timedelta(days=10) < pd.Timestamp(event["day0"]))]
    return d.sort_values("day0", ascending=False).head(top)[["ticker", "day0", "category", "x0", "fwd_1_5", "grade"]]


def card(event: pd.Series, objs: pd.DataFrame, cell_table: pd.DataFrame, cfg: dict) -> dict:
    """What the dashboard shows for one event: the label, what happened on Day 0, the cell's honest odds, similar past."""
    c = cell_table[(cell_table["pool"] == event["pool"]) & (cell_table["tier"] == event["tier"])
                   & (cell_table["era"] == event["era"])]
    c = c.iloc[0].to_dict() if len(c) else {}
    odds = ({"p_up": c["p_up"], "p_down": c["p_down"], "band": [c["band_lo"], c["band_hi"]]} if c.get("earns_odds") else None)
    mm = c.get("median_move")
    descriptive = ({"median_move_5d_pct": mm, "n": int(c.get("median_n", 0))} if mm is not None and pd.notna(mm) else None)
    return {"ticker": event["ticker"], "grade": None if pd.isna(event["grade"]) else float(event["grade"]), "day0": str(pd.Timestamp(event["day0"]).date()), "tier": event["tier"],
            "label": event["label"], "pool": event["pool"], "era": event["era"], "category": event["category"],
            "day0_move_x": None if pd.isna(event["x0"]) else round(float(event["x0"]), 2),
            "pre_drift_pct": None if pd.isna(event["pre_drift"]) else round(float(event["pre_drift"]), 2),
            "iv_ratio": None if pd.isna(event["iv_ratio0"]) else round(float(event["iv_ratio0"]), 2),
            "cell_events": int(c.get("events", 0)), "cell_current_reader": int(c.get("events_current_reader", 0)),
            "cell_older_reader": int(c.get("events_older_reader", 0)), "cell_with_outcome": int(c.get("with_outcome", 0)),
            "descriptive": descriptive,
            "odds": odds, "odds_note": None if odds else c.get("note", "too few cases"),
            "similar": [{"ticker": s.ticker, "day0": str(pd.Timestamp(s.day0).date()), "x0": None if pd.isna(s.x0) else round(float(s.x0), 2),
                         "fwd_1_5": round(float(s.fwd_1_5), 2)} for s in similar(event, objs, cfg).itertuples()]}
