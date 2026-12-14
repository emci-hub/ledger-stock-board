"""Options judge replay (JUDGE-PREREG, emci 2026-12-14). MEASUREMENT ONLY, paper only, changes no live number.
One question: on days our carried SIZE engine (boost) says BIG, do real option prices (real bid/ask) let a STRANGLE make money AFTER COSTS?
There is no CALL, PUT or directional sizing (direction and trust are flat). Every rule below is frozen in docs/plans/league/JUDGE-PREREG.md
and read from config; nothing is tuned. Amendment 4 (frozen 2026-12-14): a missing exit bid is never dropped and never 'unknown'; WORST / POINT / BEST bounds, coverage by class, boost vs dumb-volatility head-to-head on the priceable universe."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import league as LG

VERDICTS = ("JUDGE PASSES", "PROMISING, NOT PROVEN", "NOT ANSWERED", "EMPTY AFTER COSTS")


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


def _pick_legs(entry: pd.DataFrame, cfg: dict) -> dict:
    """The prereg's legs: earliest expiry at least min_dte out, nearest strike strictly above / below spot, both with a real ask and bid."""
    if entry is None or entry.empty:
        return {"fail": "no entry chain"}
    day = pd.Timestamp(entry["date"].iloc[0])
    ok_exp = entry["expiry"][(entry["expiry"] - day).dt.days >= min_dte(cfg)]
    if ok_exp.empty:
        return {"fail": "no expiry far enough out"}
    E = ok_exp.min()
    ch = entry[entry["expiry"] == E]
    spot = _spot(ch)
    if spot is None:
        return {"fail": "no spot"}
    calls, puts = ch[(ch["type"] == "C") & (ch["strike"] > spot)], ch[(ch["type"] == "P") & (ch["strike"] < spot)]
    if calls.empty or puts.empty:
        return {"fail": "no out-of-the-money strike on a side"}
    c, p = calls.loc[calls["strike"].idxmin()], puts.loc[puts["strike"].idxmax()]
    for leg in (c, p):
        if not (pd.notna(leg["ask"]) and leg["ask"] > 0 and pd.notna(leg["bid"])):
            return {"fail": "missing ask or bid on a leg"}
    return {"expiry": E, "call": c, "put": p, "spot": spot}


def _real_quote(chain, expiry, strike, typ):
    if chain is None or len(chain) == 0:
        return None
    q = chain[(chain["expiry"] == expiry) & (chain["strike"] == strike) & (chain["type"] == typ)]
    if q.empty:
        return None
    r = q.iloc[0]
    return r if (pd.notna(r["bid"]) and r["bid"] > 0) else None


def strangle_trade(entry: pd.DataFrame, exit_: pd.DataFrame, cfg: dict, window: list | None = None) -> dict:
    """One strangle from the decision day's EOD chain (entry) to the exit day's chain (exit_). Real ask in, costs always.
    Amendment 4: a missing exit bid is NEVER dropped and never 'unknown'. Per leg, three exit values:
      WORST = real exit bid else intrinsic only;  POINT = real bid else the last real bid for the same contract in `window` (up to carry_sessions
      before the exit day, newest first) less the slippage share, floored at intrinsic;  BEST = real bid else the last real ASK in `window`, floored at intrinsic.
    `window` = chain frames for the sessions before the exit day (oldest first), prepared by the caller."""
    T = cfg["paper_desk"]["trader"]
    m, com, sf = float(T["contract_multiplier"]), float(T["commission_per_contract"]), float(T["slippage_spread_fraction"])
    picked = _pick_legs(entry, cfg)
    if "fail" in picked:
        return {**_fail(picked["fail"]), "entry_ok": False}
    E, c, p = picked["expiry"], picked["call"], picked["put"]
    entry_cost = sum((r["ask"] + sf * (r["ask"] - r["bid"])) * m + com for r in (c, p))
    slip_in = sum(sf * (r["ask"] - r["bid"]) * m for r in (c, p))
    if exit_ is None or exit_.empty:
        return {**_fail("no exit quotes"), "entry_ok": True, "entry_cost": float(entry_cost)}
    ex_spot = _spot(exit_[exit_["expiry"] == E]) if (exit_["expiry"] == E).any() else _spot(exit_)
    if ex_spot is None:
        return {**_fail("no exit spot"), "entry_ok": True, "entry_cost": float(entry_cost)}
    proceeds = {"worst": 0.0, "point": 0.0, "best": 0.0}
    slip_out, sources = 0.0, []
    for r in (c, p):
        intr = max(ex_spot - r["strike"], 0.0) if r["type"] == "C" else max(r["strike"] - ex_spot, 0.0)
        q = _real_quote(exit_, E, r["strike"], r["type"])
        if q is not None:
            spread = (q["ask"] - q["bid"]) if (pd.notna(q["ask"]) and q["ask"] >= q["bid"]) else 0.0
            v = max(q["bid"] - sf * spread, 0.0)
            vals = {"worst": v, "point": v, "best": v}
            slip_out += sf * spread * m
            sources.append("real")
        else:
            carried = None
            for fr in reversed(window or []):
                carried = _real_quote(fr, E, r["strike"], r["type"])
                if carried is not None:
                    break
            if carried is not None:
                spread = (carried["ask"] - carried["bid"]) if (pd.notna(carried["ask"]) and carried["ask"] >= carried["bid"]) else 0.0
                best_px = carried["ask"] if (pd.notna(carried["ask"]) and carried["ask"] > 0) else carried["bid"]
                vals = {"worst": intr, "point": max(carried["bid"] - sf * spread, intr), "best": max(best_px, intr)}
                sources.append("carried")
            else:
                vals = {"worst": intr, "point": intr, "best": intr}
                sources.append("intrinsic")
        for k in proceeds:
            proceeds[k] += vals[k] * m - com
    klass = "intrinsic" if "intrinsic" in sources else ("carried" if "carried" in sources else "real")
    out = {"ok": True, "reason": "", "entry_ok": True, "klass": klass, "call_strike": float(c["strike"]), "put_strike": float(p["strike"]), "expiry": E,
           "entry_cost": float(entry_cost), "cost_share": float((slip_in + slip_out + 4 * com) / entry_cost)}
    for k in proceeds:
        out[f"proceeds_{k}"], out[f"net_{k}"], out[f"ret_{k}"] = float(proceeds[k]), float(proceeds[k] - entry_cost), float((proceeds[k] - entry_cost) / entry_cost)
    out["proceeds"], out["net"], out["ret"] = out["proceeds_point"], out["net_point"], out["ret_point"]
    return out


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


def price_trades(rows: pd.DataFrame, load_chain, sessions: np.ndarray, cfg: dict) -> pd.DataFrame:
    """Price every ticker-day once (selection comes later), so the NO TRADE days, the universe and every control are scored on the same strangles.
    One ticker's chain is loaded at a time. Never drops a priceable-at-entry strangle for being worthless."""
    h, carry = int(cfg["league"]["horizon"]), int(cfg["league"]["judge"]["carry_sessions"])
    sess = pd.DatetimeIndex(sorted(pd.to_datetime(sessions)))
    keep = ("ok", "entry_ok", "reason", "klass", "entry_cost", "cost_share") + tuple(f"{a}_{b}" for a in ("ret", "net") for b in ("worst", "point", "best"))
    out = []
    for t, grp in rows.groupby("ticker"):
        chain = load_chain(t)
        by = {pd.Timestamp(d): g for d, g in chain.groupby("date")} if chain is not None and len(chain) else {}
        for r in grp.itertuples(index=False):
            d = pd.Timestamp(r.date)
            i = sess.searchsorted(d)
            if i + h >= len(sess):
                tr = {**_fail("exit session not reached yet"), "entry_ok": False}
            else:
                win = [by[sess[j]] for j in range(max(i + 1, i + h - carry), i + h) if sess[j] in by]
                tr = strangle_trade(by.get(d), by.get(sess[i + h]), cfg, win)
            out.append({"ticker": t, "date": d, **{k: tr.get(k, np.nan if k.startswith(("ret", "net", "entry_cost", "cost")) else None) for k in keep}})
    return pd.DataFrame(out)


def judge_universe(trades: pd.DataFrame, cfg: dict) -> list[str]:
    """Tickers whose ENTRY chain is priceable on at least min_ticker_coverage of sessions (entry quotes only, never outcomes)."""
    need = float(cfg["league"]["judge"]["min_ticker_coverage"])
    cov = trades.groupby("ticker")["entry_ok"].apply(lambda x: x.astype(bool).mean())
    return sorted(cov[cov >= need].index)


def _week(dates: pd.Series) -> np.ndarray:
    return pd.to_datetime(dates).dt.to_period("W").astype(str).to_numpy()


def _per_date(ok: pd.DataFrame, a_col: str, b_col: str, bound: str) -> pd.DataFrame:
    """Per date: mean return of the picks in column a minus mean return of the picks in column b (same date, same universe)."""
    r = f"ret_{bound}"
    g = ok.groupby("date")
    d = pd.DataFrame({"a": g.apply(lambda x: x.loc[x[a_col], r].mean(), include_groups=False), "b": g.apply(lambda x: x.loc[x[b_col], r].mean(), include_groups=False)}).dropna()
    d["diff"] = d["a"] - d["b"]
    d["week"] = _week(pd.Series(d.index))
    return d


def _boot_mean(vals: np.ndarray, weeks: np.ndarray, L: dict) -> np.ndarray:
    uw = np.unique(weeks)
    groups = [np.where(weeks == w)[0] for w in uw]
    rng = np.random.default_rng(int(L["bootstrap"]["seed"]))
    return np.array([vals[np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])].mean() for _ in range(int(L["bootstrap"]["reps"]))]) if groups else np.array([np.nan])


def score_judge(trades: pd.DataFrame, cfg: dict) -> dict:
    """Amendment 4 verdicts. `trades` has ret_/net_ worst/point/best, klass, entry_ok, ok and sel_* flags (selection already restricted to the judge universe)."""
    L = cfg["league"]
    J = L["judge"]
    variants = list(J["variants"])
    alpha_each = float(L["alpha"]) / len(variants)
    q = lambda a: float(np.quantile(a, alpha_each)) if len(a) else float("nan")
    ent = trades[trades["entry_ok"].astype(bool)].reset_index(drop=True)             # priceable at entry
    ok = ent[ent["ok"].astype(bool)].reset_index(drop=True)                           # also has an exit spot
    rows = []
    for v in variants:
        col = f"sel_{v}"
        sel_ent = ent[ent[col].astype(bool)]
        sel = ok[ok[col].astype(bool)]
        n = int(len(sel))
        cls = sel["klass"].value_counts().to_dict()
        covered = int(cls.get("real", 0) + cls.get("carried", 0))
        coverage = covered / len(sel_ent) if len(sel_ent) else float("nan")
        row = {"variant": v, "n_selected_entry": int(len(sel_ent)), "n_selected": n, "coverage": float(coverage), "classes": {k: int(cls.get(k, 0)) for k in ("real", "carried", "intrinsic")},
               "class_mean_point": {k: (float(sel.loc[sel["klass"] == k, "ret_point"].mean()) if (sel["klass"] == k).any() else None) for k in ("real", "carried", "intrinsic")}}
        for b in ("worst", "point", "best"):
            r = sel[f"ret_{b}"].to_numpy(dtype=float)
            row[f"mean_{b}"] = float(r.mean()) if n else float("nan")
            row[f"win_{b}"] = float((r > 0).mean()) if n else float("nan")
            hh = _per_date(ok, col, "sel_dumb_top", b)
            row[f"h2h_{b}"] = float(hh["diff"].mean()) if len(hh) else float("nan")
            row[f"h2h_{b}_lo"] = q(_boot_mean(hh["diff"].to_numpy(), hh["week"].to_numpy(), L)) if len(hh) else float("nan")
            row[f"h2h_{b}_dates"] = int(len(hh))
            if b == "point":
                row["mean_point_lo"] = q(_boot_mean(sel.groupby("date")["ret_point"].mean().to_numpy(), _week(pd.Series(sel.groupby("date")["ret_point"].mean().index)), L)) if n else float("nan")
                only_b = ok.assign(_ob=ok[col].astype(bool) & ~ok["sel_dumb_top"].astype(bool), _od=ok["sel_dumb_top"].astype(bool) & ~ok[col].astype(bool))
                ex = _per_date(only_b, "_ob", "_od", b)
                row["h2h_exclusive_point"] = float(ex["diff"].mean()) if len(ex) else float("nan")
                row["mean_universe_point"] = float(ok["ret_point"].mean()) if len(ok) else float("nan")
                row["mean_not_selected_point"] = float(ok.loc[~ok[col].astype(bool), "ret_point"].mean()) if (~ok[col].astype(bool)).any() else float("nan")
        row["avg_premium"] = float(sel["entry_cost"].mean()) if n else float("nan")
        row["cost_share"] = float(sel["cost_share"].mean()) if n else float("nan")
        if n < int(L["min_n"]) or not (coverage == coverage) or coverage < float(J["min_coverage"]):
            row["verdict"] = "NOT ANSWERED"
        elif row["mean_best"] <= 0:
            row["verdict"] = "EMPTY AFTER COSTS"
        elif row["mean_point_lo"] > 0 and row["h2h_point_lo"] > 0 and row["h2h_worst"] > 0:
            row["verdict"] = "JUDGE PASSES"
        else:
            row["verdict"] = "PROMISING, NOT PROVEN"
        rows.append(row)
    return {"table": rows, "alpha_each": alpha_each, "n_priced": int(len(ok)), "n_entry_ok": int(len(ent)), "n_all": int(len(trades))}


def run_judge(size_preds: pd.DataFrame, table: pd.DataFrame, cfg: dict, load_chain, require_enabled: bool = False) -> dict:
    L = cfg["league"]
    LG._gate(L, require_enabled)
    J = L["judge"]
    need = ["ticker", "date", f"p_{J['engine']}", f"p_{J['control']}"]
    df = size_preds[need].copy()
    df["date"] = pd.to_datetime(df["date"])
    t = table.copy()
    t["date"] = pd.to_datetime(t["date"])
    sessions = np.array(sorted(t["date"].unique()))
    trades = price_trades(df[["ticker", "date"]], load_chain, sessions, cfg)
    universe = judge_universe(trades, cfg)
    all_tickers = sorted(df["ticker"].unique())
    iv = [c for c in ("iv_pct", "iv_missing") if c in t]
    if iv:
        df = df.merge(t[["ticker", "date"] + iv].drop_duplicates(["ticker", "date"]), on=["ticker", "date"], how="left")
    flagged = select_flags(df[df["ticker"].isin(universe)], cfg)                       # both engines pick from the SAME priceable universe each day
    flags = [c for c in flagged.columns if c.startswith("sel_")]
    trades = trades.merge(flagged[["ticker", "date"] + flags], on=["ticker", "date"], how="left")
    for c in flags:
        trades[c] = trades[c].fillna(False).astype(bool)
    res = score_judge(trades, cfg)
    res.update({"task": "judge", "trades": trades, "universe": universe, "gap_tickers": sorted(set(all_tickers) - set(universe)), "n_signal_days": int(flagged["date"].nunique()),
                "trades_priced": res["n_priced"], "window": [str(df["date"].min())[:10], str(df["date"].max())[:10]], "tickers": len(all_tickers)})
    return res


def diagnose(trades: pd.DataFrame, load_chain, sessions: np.ndarray, cfg: dict) -> dict:
    """READ-ONLY. Why do exit quotes go missing? For every strangle that was priceable at entry, look at each leg on the exit day and name the cause,
    and count whether a real bid existed in the few sessions before (carry-forward available). Also why entries failed and which tickers never priced."""
    L = cfg["league"]
    h, carry = int(L["horizon"]), int(L["judge"]["diagnose_carry_sessions"])
    sess = pd.DatetimeIndex(sorted(pd.to_datetime(sessions)))
    causes = {k: 0 for k in ("real bid", "exit chain missing for the ticker-day", "expiry not listed on the exit day", "strike not listed (expiry is)", "listed but bid missing or zero")}
    tr_cnt = {"priced_at_entry": 0, "both_legs_real": 0, "one_leg_real": 0, "no_leg_real": 0}
    cf = {"window_sessions": carry, "available_both": 0, "available_one": 0, "available_none": 0}
    nexp_in, nexp_out, per_ticker = [], [], {}
    t = trades.copy()
    t["date"] = pd.to_datetime(t["date"])
    for tk, grp in t.groupby("ticker"):
        chain = load_chain(tk)
        by = {pd.Timestamp(d): g for d, g in chain.groupby("date")} if chain is not None and len(chain) else {}
        n_ok = 0
        for r in grp.itertuples(index=False):
            d = pd.Timestamp(r.date)
            i = sess.searchsorted(d)
            if i + h >= len(sess):
                continue
            ent = by.get(d)
            picked = _pick_legs(ent, cfg) if ent is not None else {"fail": "no entry chain"}
            if "fail" in picked:
                continue
            n_ok += 1
            xd = sess[i + h]
            ex = by.get(xd)
            nexp_in.append(ent["expiry"].nunique())
            if ex is not None:
                nexp_out.append(ex["expiry"].nunique())
            real = carried = 0
            for leg in (picked["call"], picked["put"]):
                if ex is None or ex.empty:
                    causes["exit chain missing for the ticker-day"] += 1
                else:
                    e_rows = ex[ex["expiry"] == picked["expiry"]]
                    hit = e_rows[(e_rows["strike"] == leg["strike"]) & (e_rows["type"] == leg["type"])]
                    if e_rows.empty:
                        causes["expiry not listed on the exit day"] += 1
                    elif hit.empty:
                        causes["strike not listed (expiry is)"] += 1
                    elif pd.isna(hit.iloc[0]["bid"]) or hit.iloc[0]["bid"] <= 0:
                        causes["listed but bid missing or zero"] += 1
                    else:
                        causes["real bid"] += 1
                        real += 1
                # carry-forward: any real bid for this exact contract in the carry window up to and including the exit day
                got = False
                for j in range(max(i + h - carry, i + 1), i + h + 1):
                    g = by.get(sess[j])
                    if g is None:
                        continue
                    q = g[(g["expiry"] == picked["expiry"]) & (g["strike"] == leg["strike"]) & (g["type"] == leg["type"])]
                    if len(q) and pd.notna(q.iloc[0]["bid"]) and q.iloc[0]["bid"] > 0:
                        got = True
                        break
                carried += int(got)
            tr_cnt["priced_at_entry"] += 1
            tr_cnt["both_legs_real" if real == 2 else "one_leg_real" if real == 1 else "no_leg_real"] += 1
            cf["available_both" if carried == 2 else "available_one" if carried == 1 else "available_none"] += 1
        per_ticker[tk] = n_ok
    reasons = t.loc[~t["ok"].astype(bool), "reason"].value_counts().to_dict() if "reason" in t else {}
    return {"exit_causes": causes, "trades": tr_cnt, "carry_forward": cf, "entry_reasons": {k: int(v) for k, v in reasons.items()},
            "tickers_never_priceable": sorted(k for k, v in per_ticker.items() if v == 0), "n_tickers": len(per_ticker),
            "median_expiries_listed_entry_day": float(np.median(nexp_in)) if nexp_in else None, "median_expiries_listed_exit_day": float(np.median(nexp_out)) if nexp_out else None}


def diagnose_md(d: dict) -> str:
    tot = max(sum(d["exit_causes"].values()), 1)
    out = ["# Judge diagnosis: why do exit quotes go missing? (read-only, measurement only, changes nothing)", "",
           f"Looked at {d['trades']['priced_at_entry']} strangles that were priceable at entry, two legs each, on the exit day 5 sessions later.", "",
           "| What the exit day showed for the leg | Legs | Share |", "|---|---|---|"]
    out += [f"| {k} | {v} | {v / tot:.0%} |" for k, v in d["exit_causes"].items()]
    t = d["trades"]
    out += ["", f"Per strangle: both legs had a real exit bid in {t['both_legs_real']}, one leg in {t['one_leg_real']}, neither in {t['no_leg_real']}.",
            f"Median number of expiries listed per ticker-day: {d['median_expiries_listed_entry_day']} on the entry day vs {d['median_expiries_listed_exit_day']} on the exit day.", "",
            f"Carry-forward check (a real bid for the same contract in the last {d['carry_forward']['window_sessions']} sessions up to the exit day): "
            f"both legs {d['carry_forward']['available_both']}, one leg {d['carry_forward']['available_one']}, neither {d['carry_forward']['available_none']} strangles.", "",
            "Why entries failed (not scored):", ""]
    out += [f"- {k}: {v}" for k, v in d["entry_reasons"].items()] or ["- none"]
    nv = d["tickers_never_priceable"]
    out += ["", f"Tickers with no priceable day at all: {len(nv)} of {d['n_tickers']}" + (f" ({', '.join(nv[:40])}{' ...' if len(nv) > 40 else ''})" if nv else "") + ".", "", "Measurement only."]
    return "\n".join(out)


def _f(x, d=3):
    return "n/a" if x is None or x != x else f"{x:+.{d}f}"


def _f(x, d=3):
    return "n/a" if x is None or x != x else f"{x:+.{d}f}"


def report_md(res: dict) -> str:
    out = ["# Options judge replay: strangle or NO TRADE (measurement only, paper only, changes no live number)", ""]
    out += [f"One question: on the days boost says the next 5 days are BIG, can a real strangle (1 call + 1 put, just out of the money) make money AFTER COSTS? Real ask in, costs both ways, held 5 sessions, then sold. "
            f"No CALL or PUT here (direction and trust are flat). A missing exit bid is never dropped and never 'unknown': WORST = real bid else intrinsic only; POINT = real bid else the last real bid carried forward (floored at intrinsic); "
            f"BEST = real bid else the last real ask carried forward (a generous cap). Names are judged on {len(res.get('universe', []))} of {res.get('tickers', '?')} tickers that have usable option history; "
            f"the other {len(res.get('gap_tickers', []))} are a coverage gap and are never guessed.", ""]
    for r in res["table"]:
        c = r["classes"]
        tot = max(sum(c.values()), 1)
        out += [f"## Variant {r['variant']}: **{r['verdict']}**", "",
                f"Coverage (both legs have a real or carried bid): **{r['coverage']:.0%}** of {r['n_selected_entry']} strangles priceable at entry. Of the {r['n_selected']} scored: real both legs {c['real']} ({c['real'] / tot:.0%}), carried {c['carried']} ({c['carried'] / tot:.0%}), intrinsic-only leg {c['intrinsic']} ({c['intrinsic'] / tot:.0%}). "
                f"Costs eat {r['cost_share']:.0%} of the premium (average premium ${r['avg_premium']:.0f}).", "",
                "| Exit assumption | Avg net return per strangle | Win rate | Boost picks minus dumb-volatility picks (same dates) | Lower end |", "|---|---|---|---|---|"]
        for b, name in (("worst", "WORST (real bid, else intrinsic)"), ("point", "POINT (carried bid, intrinsic floor)"), ("best", "BEST (carried ask, intrinsic floor)")):
            out.append(f"| {name} | {_f(r[f'mean_{b}'])} | {r[f'win_{b}']:.0%} | {_f(r[f'h2h_{b}'])} over {r[f'h2h_{b}_dates']} dates | {_f(r[f'h2h_{b}_lo'])} |")
        cm = r["class_mean_point"]
        out += ["", f"POINT average by class: real {_f(cm['real'])}, carried {_f(cm['carried'])}, intrinsic-only {_f(cm['intrinsic'])}. Every priceable-at-entry strangle is in the table; none is dropped for being worthless. "
                f"Universe average {_f(r['mean_universe_point'])}, NO TRADE days (not selected) {_f(r['mean_not_selected_point'])}. Boost-only vs dumb-only picks (exclusive sets): {_f(r['h2h_exclusive_point'])}.", ""]
    verdicts = [r["verdict"] for r in res["table"]]
    if all(v == "EMPTY AFTER COSTS" for v in verdicts):
        out.append("**EMPTY AFTER COSTS** even on the BEST exit assumption. Per emci's ruling: stop linking and fix the inputs (Finnhub talk, relationships, anchors). No layers added to rescue it.")
    elif "JUDGE PASSES" in verdicts:
        out.append("**JUDGE PASSES.** Still paper only: the next step needs emci's yes before anything is wired.")
    elif all(v == "NOT ANSWERED" for v in verdicts):
        out.append("**NOT ANSWERED.** Not enough covered strangles to read a verdict.")
    else:
        out.append("**Not proven.** The bars are not all cleared; nothing gets wired.")
    gap = res.get("gap_tickers", [])
    out += ["", f"Coverage gap, no usable option history (never guessed): {len(gap)} tickers" + (f" ({', '.join(gap[:60])}{' ...' if len(gap) > 60 else ''})" if gap else "") + ".",
            f"Alpha per variant {res['alpha_each']:.3f}. Overlapping 5-day holds on one ticker are correlated, end-of-day quotes are not tradable fills, carried bids can be up to a few sessions old, and entering at the decision day's close is slightly generous: read the numbers as bounds, not fills.",
            "", "Measurement only. Nothing is blended, gated or wired here."]
    return "\n".join(out)
