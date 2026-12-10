"""Step 0 mini test (dial driver_lab.mini_test): QUIET vs EVENT, descriptive only. No pass/fail, no trading rule,
no model, not a trial. Per ticker and regime: share of days, average |daily move|, average |10-day move|,
correlation with SMH, ATM IV minus the realised vol that followed (where options exist), ATM option spread % of mid,
and QUIET days that moved > big_move_x x normal (UNEXPLAINED: the sanity check for missed events).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .regimes import tag


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("mini_test") or {}


def daily_frame(stock: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    M = settings(cfg)
    s = stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date").reset_index(drop=True)
    adj = s["adj_close"].astype("float64")
    lr = np.log(adj).diff()
    out = pd.DataFrame({"date": s["date"], "adj_close": adj, "ret": adj.pct_change() * 100,
                        "move_10": (adj.shift(-M["move_days"]) / adj - 1).abs() * 100})
    n = M["rv_days"]
    fwd = [np.std(lr.iloc[i + 1:i + n + 1], ddof=1) * np.sqrt(252) if i + n < len(lr) else np.nan for i in range(len(lr))]
    out["rv_next"] = fwd
    return out


def atm_pairs(o: pd.DataFrame, closes: pd.Series, dte_lo: float, dte_hi: float) -> pd.DataFrame:
    """Per day: bid/ask of the ATM call and put (same expiry and strike; expiry inside [dte_lo, dte_hi] nearest its
    middle; strike nearest the raw close). Days without both legs are left out."""
    c = o[o["dte"].between(dte_lo, dte_hi)].assign(close=lambda x: x["date"].map(closes)).dropna(subset=["close"])
    if c.empty:
        return pd.DataFrame(columns=["date", "bid_c", "ask_c", "bid_p", "ask_p"])
    w = c.pivot_table(index=["date", "expiry", "strike", "close", "dte"], columns="type", values=["bid", "ask"],
                      aggfunc="first")
    w.columns = [f"{a}_{b.lower()}" for a, b in w.columns]
    w = w.reset_index()
    for col in ("bid_c", "ask_c", "bid_p", "ask_p"):
        if col not in w:
            w[col] = np.nan
    w = w.dropna(subset=["bid_c", "ask_c", "bid_p", "ask_p"])
    w = w.assign(_d=(w["dte"] - (dte_lo + dte_hi) / 2).abs(), _k=(w["strike"] - w["close"]).abs())
    return w.sort_values(["date", "_d", "_k"]).drop_duplicates("date")[["date", "bid_c", "ask_c", "bid_p", "ask_p"]]


def option_frame(opts: pd.DataFrame, closes: pd.Series, cfg: dict) -> pd.DataFrame:
    """Per day: ATM ~30-day IV (calls+puts averaged) and the ATM 30-45 DTE call+put spread as % of mid."""
    from .features import atm_iv_series
    M = settings(cfg)
    if opts is None or opts.empty:
        return pd.DataFrame(columns=["date", "iv_atm", "spread_pct"])
    o = opts.assign(date=pd.to_datetime(opts["date"]), expiry=pd.to_datetime(opts["expiry"]))
    o = o.assign(dte=(o["expiry"] - o["date"]).dt.days)
    iv = atm_iv_series(dict(tuple(o.groupby("date"))), lambda d: closes.get(d), M["iv_target_dte"])
    p = atm_pairs(o, closes, *M["spread_dte"])
    mid = (p["bid_c"] + p["ask_c"] + p["bid_p"] + p["ask_p"]) / 2
    sp = ((p["ask_c"] + p["ask_p"] - p["bid_c"] - p["bid_p"]) / mid * 100).where(mid > 0)
    out = pd.DataFrame({"date": iv.index, "iv_atm": iv.values})
    return out.merge(pd.DataFrame({"date": pd.to_datetime(p["date"]), "spread_pct": sp}), on="date", how="outer")


def ticker_table(name: str, group: str, day: pd.DataFrame, tags: pd.DataFrame, opt: pd.DataFrame,
                 smh_ret: pd.Series | None, cfg: dict) -> tuple[list[dict], pd.DataFrame]:
    M = settings(cfg)
    d = day.merge(tags, on="date", how="inner")
    d = d[(d["date"] >= M["start"]) & (d["date"] <= M["end"])]
    d = d.merge(opt, on="date", how="left") if len(opt) else d.assign(iv_atm=np.nan, spread_pct=np.nan)
    d["smh"] = d["date"].map(smh_ret) if smh_ret is not None else np.nan
    med = d["ret"].abs().median()
    d["unexplained"] = (d["regime"] == "QUIET") & (d["ret"].abs() > M["big_move_x"] * med)
    rows = []
    for reg, g in d.groupby("regime"):
        both = g[["ret", "smh"]].dropna()
        gap = (g["iv_atm"] - g["rv_next"]) * 100
        rows.append({"ticker": name, "group": group, "regime": reg, "days": int(len(g)),
                     "pct_days": round(len(g) / len(d) * 100, 1) if len(d) else np.nan,
                     "avg_abs_move": round(float(g["ret"].abs().mean()), 2),
                     "avg_abs_10d": round(float(g["move_10"].mean()), 2),
                     "corr_smh": round(float(both["ret"].corr(both["smh"])), 2) if len(both) > 20 and name != "SMH" else np.nan,
                     "iv_minus_rv": round(float(gap.mean()), 1) if gap.notna().sum() > 20 else np.nan,
                     "spread_pct": round(float(g["spread_pct"].median()), 1) if g["spread_pct"].notna().sum() > 20 else np.nan,
                     "unexplained": int(g["unexplained"].sum())})
    return rows, d


def svg_chart(name: str, d: pd.DataFrame, width: int = 1000, height: int = 240) -> str:
    """Price line (adjusted close) with EVENT days shaded. Plain SVG, no extra packages."""
    d = d.dropna(subset=["adj_close"]).reset_index(drop=True)
    if d.empty:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="40"><text x="8" y="24">{name}: no data</text></svg>'
    pad, n = 30, len(d)
    lo, hi = float(d["adj_close"].min()), float(d["adj_close"].max())
    x = lambda i: pad + (width - 2 * pad) * i / max(n - 1, 1)  # noqa: E731
    y = lambda v: height - pad - (height - 2 * pad) * (v - lo) / ((hi - lo) or 1)  # noqa: E731
    bands, start = [], None
    ev = (d["regime"] == "EVENT").tolist() + [False]
    for i, e in enumerate(ev):
        if e and start is None:
            start = i
        if not e and start is not None:
            bands.append((start, i - 1))
            start = None
    rects = "".join(f'<rect x="{x(a) - 0.5:.1f}" y="{pad}" width="{max(x(b) - x(a) + 1, 1):.1f}" '
                    f'height="{height - 2 * pad}" fill="#f5c26b" fill-opacity="0.35"/>' for a, b in bands)
    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(d["adj_close"]))
    first, last = d["date"].iloc[0].date(), d["date"].iloc[-1].date()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="sans-serif" '
            f'font-size="12"><title>{name}: adjusted close, EVENT days shaded</title>{rects}'
            f'<polyline fill="none" stroke="#1f4e79" stroke-width="1.2" points="{pts}"/>'
            f'<text x="{pad}" y="18">{name} (adjusted close; shaded = EVENT window)</text>'
            f'<text x="{pad}" y="{height - 8}">{first}</text><text x="{width - pad - 70}" y="{height - 8}">{last}</text></svg>')


def earnings_gaps(earnings: pd.DataFrame | None, start, end, max_gap_days: int = 120) -> list[str]:
    if earnings is None or earnings.empty:
        return ["no earnings dates at all"]
    d = pd.to_datetime(earnings["report_date"]).sort_values()
    d = d[(d >= pd.Timestamp(start) - pd.Timedelta(days=100)) & (d <= pd.Timestamp(end))]
    out = []
    for a, b in zip(d.iloc[:-1], d.iloc[1:]):
        if (b - a).days > max_gap_days:
            out.append(f"no report between {a.date()} and {b.date()}")
    if len(d) and (pd.Timestamp(end) - d.iloc[-1]).days > max_gap_days:
        out.append(f"no report after {d.iloc[-1].date()}")
    return out
