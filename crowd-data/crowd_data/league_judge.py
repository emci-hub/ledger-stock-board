"""Options judge replay (JUDGE-PREREG, emci 2026-12-14). MEASUREMENT ONLY, paper only, changes no live number.
One question: on days our carried SIZE engine (boost) says BIG, do real option prices (real bid/ask) let a STRANGLE make money AFTER COSTS?
There is no CALL, PUT or directional sizing (direction and trust are flat). Every rule below is frozen in docs/plans/league/JUDGE-PREREG.md
and read from config; nothing is tuned. A day with no usable quote is NOT SCORED and counted in coverage, never filled in."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import league as LG

VERDICTS = ("JUDGE PASSES", "PROMISING, NOT PROVEN", "UNDECIDED", "EMPTY AFTER COSTS")


def min_dte(cfg: dict) -> int:
    """Earliest expiry that still covers the reaction window plus the buffer, from the trader config (no copied number)."""
    T = cfg["paper_desk"]["trader"]
    return math.ceil(T["reaction_sessions"] * 7 / 5) + int(T["expiry_buffer_days"])


def _spot(chain: pd.DataFrame) -> float | None:
    """The chain's own underlying close; if it is missing, the at-the-money put-call-parity estimate (S = K + C - P at the strike where C ~ P)."""
    u = pd.to_numeric(chain["underlying_close"], errors="coerce").dropna() if "underlying_close" in chain else pd.Series(dtype=float)
    if len(u):
        return float(u.median())
    mid = ((chain["bid"] + chain["ask"]) / 2).where(chain["ask"] >= chain["bid"])
    c = pd.Series(mid[chain["type"] == "C"].to_numpy(), index=chain.loc[chain["type"] == "C", "strike"].to_numpy())
    p = pd.Series(mid[chain["type"] == "P"].to_numpy(), index=chain.loc[chain["type"] == "P", "strike"].to_numpy())
    both = pd.concat([c[~c.index.duplicated()], p[~p.index.duplicated()]], axis=1, keys=["c", "p"]).dropna()
    if both.empty:
        return None
    gap = (both["c"] - both["p"])
    k = gap.abs().idxmin()
    return float(k + gap.loc[k])


def _fail(reason: str) -> dict:
    return {"ok": False, "reason": reason, "ret": np.nan, "net": np.nan, "entry_cost": np.nan, "proceeds": np.nan, "cost_share": np.nan}


def strangle_trade(entry: pd.DataFrame, exit_: pd.DataFrame, cfg: dict) -> dict:
    """One strangle from the decision day's EOD chain (entry) to the exit day's chain (exit_). Real ask in, real bid out, costs always."""
    T = cfg["paper_desk"]["trader"]
    m, com, sf = float(T["contract_multiplier"]), float(T["commission_per_contract"]), float(T["slippage_spread_fraction"])
    if entry is None or entry.empty:
        return _fail("no entry chain")
    day = pd.Timestamp(entry["date"].iloc[0])
    ok_exp = entry["expiry"][(entry["expiry"] - day).dt.days >= min_dte(cfg)]
    if ok_exp.empty:
        return _fail("no expiry far enough out")
    E = ok_exp.min()
    ch = entry[entry["expiry"] == E]
    spot = _spot(ch)
    if spot is None:
        return _fail("no spot")
    calls, puts = ch[(ch["type"] == "C") & (ch["strike"] > spot)], ch[(ch["type"] == "P") & (ch["strike"] < spot)]
    if calls.empty or puts.empty:
        return _fail("no out-of-the-money strike on a side")
    c, p = calls.loc[calls["strike"].idxmin()], puts.loc[puts["strike"].idxmax()]
    for leg in (c, p):
        if not (pd.notna(leg["ask"]) and leg["ask"] > 0 and pd.notna(leg["bid"])):
            return _fail("missing ask or bid on a leg")
    entry_cost = sum((r["ask"] + sf * (r["ask"] - r["bid"])) * m + com for r in (c, p))
    slip_in = sum(sf * (r["ask"] - r["bid"]) * m for r in (c, p))
    if exit_ is None or exit_.empty:
        return _fail("no exit quotes")
    ex_spot = _spot(exit_[exit_["expiry"] == E]) if (exit_["expiry"] == E).any() else _spot(exit_)
    if ex_spot is None:
        return _fail("no exit spot")
    proceeds, slip_out = 0.0, 0.0
    for r in (c, p):
        hit = exit_[(exit_["expiry"] == E) & (exit_["strike"] == r["strike"]) & (exit_["type"] == r["type"])]
        q = hit.iloc[0] if len(hit) else None
        if q is not None and pd.notna(q["bid"]) and q["bid"] > 0:
            spread = (q["ask"] - q["bid"]) if (pd.notna(q["ask"]) and q["ask"] >= q["bid"]) else 0.0
            val = max(q["bid"] - sf * spread, 0.0)                         # real bid out, less the slippage share
            slip_out += sf * spread * m
        else:
            val = max(ex_spot - r["strike"], 0.0) if r["type"] == "C" else max(r["strike"] - ex_spot, 0.0)   # no real bid: intrinsic value
        proceeds += val * m - com
    net = proceeds - entry_cost
    return {"ok": True, "reason": "", "call_strike": float(c["strike"]), "put_strike": float(p["strike"]), "expiry": E, "entry_cost": float(entry_cost),
            "proceeds": float(proceeds), "net": float(net), "ret": float(net / entry_cost),
            "cost_share": float((slip_in + slip_out + 4 * com) / entry_cost)}


def select_flags(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """SELECTED = top share of each day's cross-section by P(big). Uses nothing from any other day. The IV-cheap variant also needs a known, low IV percentile."""
    J = cfg["league"]["judge"]
    out = df.sort_values(["date", "ticker"]).reset_index(drop=True)
    k = np.ceil(float(J["top_frac"]) * out.groupby("date")["ticker"].transform("size")).astype(int)
    for col, eng in (("sel_boost_top", J["engine"]), ("sel_dumb_top", J["control"])):
        out[col] = out.groupby("date")[f"p_{eng}"].rank(method="first", ascending=False) <= k
    if {"iv_pct", "iv_missing"} <= set(out.columns):
        out["sel_boost_top_iv_cheap"] = out["sel_boost_top"] & (out["iv_missing"] == 0) & (out["iv_pct"] <= float(J["iv_cap"]))
    else:
        out["sel_boost_top_iv_cheap"] = False
    return out


def price_trades(flagged: pd.DataFrame, load_chain, sessions: np.ndarray, cfg: dict) -> pd.DataFrame:
    """Price every ticker-day (so the NO TRADE days and the 'all days' control are scored too). One ticker's chain is loaded at a time."""
    h = int(cfg["league"]["horizon"])
    sess = pd.DatetimeIndex(sorted(pd.to_datetime(sessions)))
    rows = []
    for t, grp in flagged.groupby("ticker"):
        chain = load_chain(t)
        by = {pd.Timestamp(d): g for d, g in chain.groupby("date")} if chain is not None and len(chain) else {}
        for r in grp.itertuples(index=False):
            d = pd.Timestamp(r.date)
            i = sess.searchsorted(d)
            if i + h >= len(sess):
                tr = _fail("exit session not reached yet")
            else:
                tr = strangle_trade(by.get(d), by.get(sess[i + h]), cfg)
            rows.append({"ticker": t, "date": d, **{k: v for k, v in tr.items() if k in ("ok", "reason", "ret", "net", "entry_cost", "cost_share")},
                         **{c: getattr(r, c) for c in flagged.columns if c.startswith("sel_")}})
    return pd.DataFrame(rows)


def score_judge(trades: pd.DataFrame, cfg: dict) -> dict:
    L = cfg["league"]
    J = L["judge"]
    variants = list(J["variants"])
    alpha_each = float(L["alpha"]) / len(variants)
    ok = trades[trades["ok"].astype(bool)].reset_index(drop=True)
    ret = ok["ret"].to_numpy(dtype=float)
    draws = LG._boot_draws(pd.to_datetime(ok["date"]), L) if len(ok) else []
    dumb = ok["sel_dumb_top"].to_numpy(dtype=bool) if "sel_dumb_top" in ok else np.zeros(len(ok), bool)

    def mean(x):
        return float(np.mean(x)) if len(x) else float("nan")

    rows = []
    for v in variants:
        col = f"sel_{v}"
        flag_all = trades[col].astype(bool)
        sel = ok[col].to_numpy(dtype=bool)
        n = int(sel.sum())
        m_sel, m_all, m_dumb, m_no = mean(ret[sel]), mean(ret), mean(ret[dumb]), mean(ret[~sel])
        b_sel, b_dif, b_dumb = [], [], []
        for i in draws:
            r, s, dm = ret[i], sel[i], dumb[i]
            if s.any():
                b_sel.append(r[s].mean())
                b_dif.append(r[s].mean() - r.mean())
                if dm.any():
                    b_dumb.append(r[s].mean() - r[dm].mean())
        q = lambda a: float(np.quantile(a, alpha_each)) if len(a) else float("nan")
        mean_lo, dif_lo = q(b_sel), q(b_dif)
        if n < int(L["min_n"]):
            verdict = "UNDECIDED"
        elif m_sel <= 0:
            verdict = "EMPTY AFTER COSTS"
        elif mean_lo > 0 and dif_lo > 0:
            verdict = "JUDGE PASSES"
        else:
            verdict = "PROMISING, NOT PROVEN"
        rows.append({"variant": v, "n_selected": n, "coverage": float(trades.loc[flag_all, "ok"].astype(bool).mean()) if flag_all.any() else float("nan"),
                     "mean_net": m_sel, "mean_net_lo": mean_lo, "median_net": float(np.median(ret[sel])) if n else float("nan"),
                     "win_rate": float((ret[sel] > 0).mean()) if n else float("nan"), "mean_all": m_all, "mean_not_selected": m_no,
                     "diff_vs_all": m_sel - m_all, "diff_vs_all_lo": dif_lo, "mean_dumb_top": m_dumb, "diff_vs_dumb": m_sel - m_dumb, "diff_vs_dumb_lo": q(b_dumb),
                     "avg_premium": float(ok.loc[sel, "entry_cost"].mean()) if n else float("nan"),
                     "cost_share": float(ok.loc[sel, "cost_share"].mean()) if n else float("nan"), "verdict": verdict})
    return {"table": rows, "alpha_each": alpha_each, "n_priced": int(len(ok)), "n_all": int(len(trades))}


def run_judge(size_preds: pd.DataFrame, table: pd.DataFrame, cfg: dict, load_chain, require_enabled: bool = False) -> dict:
    L = cfg["league"]
    LG._gate(L, require_enabled)
    J = L["judge"]
    need = ["ticker", "date", f"p_{J['engine']}", f"p_{J['control']}"]
    df = size_preds[need].copy()
    df["date"] = pd.to_datetime(df["date"])
    t = table.copy()
    t["date"] = pd.to_datetime(t["date"])
    iv = [c for c in ("iv_pct", "iv_missing") if c in t]
    if iv:
        df = df.merge(t[["ticker", "date"] + iv].drop_duplicates(["ticker", "date"]), on=["ticker", "date"], how="left")
    flagged = select_flags(df, cfg)
    trades = price_trades(flagged, load_chain, np.array(sorted(t["date"].unique())), cfg)
    res = score_judge(trades, cfg)
    res.update({"task": "judge", "trades": trades, "n_signal_days": int(flagged["date"].nunique()), "trades_priced": res["n_priced"],
                "window": [str(flagged["date"].min())[:10], str(flagged["date"].max())[:10]], "tickers": int(flagged["ticker"].nunique())})
    return res


def _f(x, d=3):
    return "n/a" if x is None or x != x else f"{x:+.{d}f}"


def report_md(res: dict) -> str:
    out = ["# Options judge replay: strangle or NO TRADE (measurement only, paper only, changes no live number)", ""]
    out += ["One question: on the days boost says the next 5 days are BIG, can a real strangle (1 call + 1 put, just out of the money) make money AFTER COSTS? "
            "Real bid and ask only: pay the ask in, receive the bid out, plus slippage and commissions both ways. Held 5 sessions, then sold. "
            "No CALL or PUT here (direction and trust are flat). Days with no usable quote are not scored; coverage shows how many that is.", "",
            "| Variant | Priceable selected | Coverage | Avg net return per strangle | Lower end | Win rate | All days | NO TRADE days | Selected minus all days (lower end) | Selected minus dumb volatility picks (lower end) | Costs eat | Verdict |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["table"]:
        out.append(f"| {r['variant']} | {r['n_selected']} | {r['coverage']:.0%} | {_f(r['mean_net'])} | {_f(r['mean_net_lo'])} | {r['win_rate']:.0%} | {_f(r['mean_all'])} | {_f(r['mean_not_selected'])} | "
                   f"{_f(r['diff_vs_all'])} ({_f(r['diff_vs_all_lo'])}) | {_f(r['diff_vs_dumb'])} ({_f(r['diff_vs_dumb_lo'])}) | {r['cost_share']:.0%} | **{r['verdict']}** |")
    verdicts = [r["verdict"] for r in res["table"]]
    out += [""]
    if all(v == "EMPTY AFTER COSTS" for v in verdicts):
        out.append("**EMPTY AFTER COSTS.** Per emci's ruling: stop linking and fix the inputs (Finnhub talk, relationships, anchors). No layers added to rescue it.")
    elif "JUDGE PASSES" in verdicts:
        out.append("**JUDGE PASSES** on at least one variant. Still paper only: the next step needs emci's yes before anything is wired.")
    else:
        out.append("**Not proven.** No variant clears both bars; nothing gets wired.")
    out += ["", f"Alpha per variant {res['alpha_each']:.3f} (split over the variants). Overlapping 5-day holds on one ticker are correlated, end-of-day quotes are not tradable fills, "
            "and entering at the decision day's close is slightly generous: read the numbers as an upper bound.", "", "Measurement only. Nothing is blended, gated or wired here."]
    return "\n".join(out)
