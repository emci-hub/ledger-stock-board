"""Pillar-to-complex dose propagation (ANCHOR-PREREG Amendment 3). Measured weights from stored prices, timing carried, $0, measurement only."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import league_audit as AU
from . import league_tags as LT
from .event_objects import wilson


def pair_weights(abn: pd.DataFrame, smh: pd.Series | None, pillars: list[str], cfg: dict, layers: dict | None = None) -> pd.DataFrame:
    """Per (pillar, name): n big days, raw / SMH / layer-peer-ex-pillar captures, Wilson lower bound on the PRIMARY adjustment.
    Primary = leave-one-out layer peers (Amendment 4), SMH fallback when a layer has too few peers. weight = primary capture only when significant."""
    S = cfg["league"]["anchor"]["pillars"]
    minp = int(S.get("min_peers", 3))
    x = abn / abn.abs().mean()
    smh_adj = abn.sub(smh, axis=0) if smh is not None else abn
    xs = smh_adj / smh_adj.abs().mean()
    members = {}
    for t, l in (layers or {}).items():
        members.setdefault(l, []).append(t)
    rows = []
    for p in pillars:
        if p not in x:
            continue
        big = x[p].abs() >= float(S["big_x"])
        if int(big.sum()) < int(S["min_days"]):
            continue
        sg = np.sign(x[p][big])

        def cap(y):
            ok = y.notna()
            n = int(ok.sum())
            if n < int(S["min_days"]):
                return None
            lo, _ = wilson(int((np.sign(y[ok]) == sg[ok]).sum()), n)
            return n, float((sg[ok] * y[ok]).median()), lo
        for b in x.columns:
            if b == p:
                continue
            peers = [c for c in members.get((layers or {}).get(b), []) if c not in (p, b) and c in abn.columns]
            eq = None
            if len(peers) >= minp:
                m = abn[peers].mean(axis=1)
                adj_eq = abn[b] - m
                eq = cap((adj_eq / adj_eq.abs().mean())[big])
                quiet = (x[p].abs() < float(S.get("quiet_x", 1.0))) & m.notna() & abn[b].notna()
                v = float(m[quiet].var())
                beta = float(np.cov(abn[b][quiet], m[quiet])[0, 1] / v) if quiet.sum() > 30 and v > 0 else 1.0
                adj_b = abn[b] - beta * m
                if S.get("adjust", "peer_beta_quiet") == "peer_equal":
                    prim, used = eq, f"layer peers ex-pillar, equal weight ({len(peers)})"
                else:
                    prim, used = cap((adj_b / adj_b.abs().mean())[big]), f"layer peers ex-pillar, beta {beta:.2f} from quiet days ({len(peers)})"
            else:
                used = "SMH fallback (too few layer peers)"
                prim = cap(xs[b][big])
            raw, sm = cap(x[b][big]), cap(xs[b][big])
            if prim is None or raw is None:
                continue
            rows.append({"pillar": p, "name": b, "n": prim[0], "capture_raw": raw[1], "capture_smh": None if sm is None else sm[1], "capture_peer_equal": None if eq is None else eq[1], "same_lo_peer_equal": None if eq is None else eq[2], "capture_sector": prim[1],
                         "same_lo_sector": prim[2], "same_lo_raw": raw[2], "same_lo_smh": None if sm is None else sm[2], "adjust_used": used})
    if not rows:
        return pd.DataFrame(columns=["pillar", "name", "n", "capture_raw", "capture_smh", "capture_peer_equal", "same_lo_peer_equal", "capture_sector", "same_lo_sector", "same_lo_raw", "same_lo_smh", "adjust_used", "weight", "flag"])
    out = pd.DataFrame(rows)
    sig = out["same_lo_sector"] > 0.5
    out["weight"] = np.where(sig, out["capture_sector"], 0.0)
    out["flag"] = np.where(sig, "measured, " + out["adjust_used"], "no measurable drag after the adjustment (" + out["adjust_used"] + ")")
    return out


def layer_map(root: Path, cfg: dict) -> dict:
    tab = root / cfg["paper_desk"]["day"]["table_file"]
    d = pd.read_parquet(tab, columns=["ticker", "date", "layer"])
    d = d[d["layer"].notna() & (d["layer"] != "unavailable")].sort_values("date").groupby("ticker")["layer"].last()
    return d.to_dict()


def propagate(anchors: pd.DataFrame, weights: pd.DataFrame, bars: dict) -> pd.DataFrame:
    """anchors: ticker, day0 (session the effect lands on), sign (+1/-1/0 binary), dose (>=0 size). Returns one row per (name, day0)."""
    if anchors.empty or weights.empty:
        return pd.DataFrame(columns=["ticker", "day0", "prop_dose", "prop_binary", "from_pillars"])
    w = weights[weights["weight"] != 0]
    rows = []
    for a in anchors.itertuples():
        for r in w[w["pillar"] == a.ticker].itertuples():
            if r.name not in bars:
                continue
            rows.append({"ticker": r.name, "day0": pd.Timestamp(a.day0), "pillar": a.ticker,
                         "prop_dose": float(a.sign) * float(a.dose) * r.weight if a.sign != 0 else 0.0,
                         "prop_binary": abs(r.weight) if a.sign == 0 else 0.0})
    if not rows:
        return pd.DataFrame(columns=["ticker", "day0", "prop_dose", "prop_binary", "from_pillars"])
    d = pd.DataFrame(rows)
    return d.groupby(["ticker", "day0"], as_index=False).agg(prop_dose=("prop_dose", "sum"), prop_binary=("prop_binary", "sum"), from_pillars=("pillar", lambda x: ",".join(sorted(set(x)))))


def manual_anchor_rows(cfg: dict, bars: dict) -> pd.DataFrame:
    """Typed forward anchors -> the session the effect lands on (after bell = next session). Labelled manual."""
    rows = []
    for m in cfg["league"]["anchor"]["pillars"].get("manual_anchors", []) or []:
        b = bars.get(m["ticker"])
        day = pd.Timestamp(m["date"])
        if b is not None:
            idx = b.index
            i = idx.searchsorted(day, side="right" if m["timing"] == "after bell" else "left")
            d0 = idx[i] if i < len(idx) else pd.Timestamp(day) + pd.offsets.BDay(1 if m["timing"] == "after bell" else 0)
        else:
            d0 = day + pd.offsets.BDay(1 if m["timing"] == "after bell" else 0)
        rows.append({"ticker": m["ticker"], "day0": d0, "sign": float(m["sign"]), "dose": 0.5, "source": "manual"})
    return pd.DataFrame(rows)


def tonight_table(weights: pd.DataFrame, anchors: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    rows = []
    for a in anchors.itertuples():
        for n in names:
            if n == a.ticker:
                rows.append({"anchor": a.ticker, "lands": str(pd.Timestamp(a.day0).date()), "name": n, "weight": None, "dose": None, "binary_flag": None, "why": "is the anchor (own binary anchor)"})
                continue
            w = weights[(weights["pillar"] == a.ticker) & (weights["name"] == n)]
            if w.empty:
                rows.append({"anchor": a.ticker, "lands": str(pd.Timestamp(a.day0).date()), "name": n, "weight": None, "dose": 0.0, "binary_flag": 0.0, "why": "no measured weight (pillar thin or pair not measurable)"})
                continue
            w = w.iloc[0]
            rows.append({"anchor": a.ticker, "lands": str(pd.Timestamp(a.day0).date()), "name": n, "weight": round(float(w["weight"]), 3),
                         "dose": 0.0 if a.sign == 0 else round(float(a.sign) * float(a.dose) * w["weight"], 3),
                         "binary_flag": round(abs(float(w["weight"])), 3) if a.sign == 0 else 0.0,
                         "why": w["flag"] + f" (n={int(w['n'])}, raw {w['capture_raw']:.2f}, sector {w['capture_sector']:.2f})"})
    return pd.DataFrame(rows)


def run(root: Path, cfg: dict) -> dict:
    S = cfg["league"]["anchor"]["pillars"]
    tab = root / cfg["paper_desk"]["day"]["table_file"]
    tickers = sorted(pd.read_parquet(tab, columns=["ticker"])["ticker"].unique())
    abn, smh = AU._wide(root, sorted(set(tickers) | set(S["named"])), S["start"])
    pillars = [p for p in S["named"] if p in abn]
    layers = layer_map(root, cfg)
    wts = pair_weights(abn, smh, pillars, cfg, layers)
    (root / cfg["league"]["out_dir"]).mkdir(parents=True, exist_ok=True)
    wts.to_parquet(root / cfg["league"]["out_dir"] / "pillar_weights.parquet", index=False)     # the live poll reads these to dose linked names
    bars = {t: b for t in abn.columns if (b := AU.LA._bars(root, t)) is not None}
    manual = manual_anchor_rows(cfg, bars)
    tn = tonight_table(wts, manual, S["tonight_names"])
    reached = {a: int(((wts["pillar"] == a) & (wts["weight"] != 0)).sum()) for a in pillars}
    allw = wts[wts["weight"] != 0]
    joined = None
    lc = root / cfg["league"]["out_dir"]
    if (lc / "anchor_tags.parquet").exists() and (lc / "anchor_columns.parquet").exists():
        tg = pd.read_parquet(lc / "anchor_tags.parquet")
        a = tg[tg["ticker"].isin(pillars)][[c for c in ("ticker", "day0", "sign", "trust") if c in tg.columns]].copy()
        a["dose"] = float(cfg["league"]["anchor"]["news_tag_dose"]) * (a.pop("trust") if "trust" in a.columns else 1.0)
        a = pd.concat([a, manual[["ticker", "day0", "sign", "dose"]]], ignore_index=True) if len(manual) else a
        pr = propagate(a, wts, bars)
        cols = pd.read_parquet(lc / "anchor_columns.parquet").drop(columns=[c for c in ("prop_dose", "prop_binary") if c in pd.read_parquet(lc / "anchor_columns.parquet").columns])
        cols = cols.merge(pr[["ticker", "day0", "prop_dose", "prop_binary"]].rename(columns={"day0": "date"}), on=["ticker", "date"], how="left")
        cols[["prop_dose", "prop_binary"]] = cols[["prop_dose", "prop_binary"]].fillna(0.0)
        cols.to_parquet(lc / "anchor_columns.parquet", index=False)
        joined = {"rows": len(cols), "rows_with_prop_dose": int((cols["prop_dose"] != 0).sum()), "rows_with_prop_binary": int((cols["prop_binary"] != 0).sum())}
    return {"joined": joined, "weights": wts, "tonight": tn, "reached_per_pillar": reached, "names_reached_any_pillar": int(allw["name"].nunique()), "names": len(abn.columns), "pillars": pillars,
            "manual": manual}


def report_md(res: dict) -> str:
    return "\n".join(["# Pillar-to-complex dose (measurement only, $0, manual anchors labelled)", "",
                      f"Pillars used: {res['pillars']} (ANT/others with too few big days excluded)", f"Names reached by at least one pillar (sector-adjusted, significant): {res['names_reached_any_pillar']} of {res['names']}",
                      f"Names reached per pillar: {res['reached_per_pillar']}", f"Joined into anchor_columns.parquet (prop_dose, prop_binary): {res['joined']}", "", "## Tonight (manual anchor: ORCL earnings after the bell, binary)", "```\n" + res["tonight"].to_string(index=False) + "\n```", ""])
