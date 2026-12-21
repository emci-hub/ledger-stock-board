"""Timing study + Earned Evidence Rating (docs/plans/timing/TIMING-PREREG.md, frozen before any result). MEASUREMENT ONLY.
Real stored quotes only: every straddle is bought at the ASK on both legs and sold at the BID, fees both ways (same rule as vol_target).
Direction is never used: a straddle has no side, and a single-leg result is never picked by direction. No model, no AI, $0.
Rules live in config `timing_study`; this file holds arithmetic only. Missing quote = the case is dropped and counted, never guessed."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import event_decay as ED
from .clean_options import read_options
from .regimes import REPO


def settings(cfg: dict) -> dict:
    return cfg["timing_study"]


def config_hash(cfg: dict) -> str:
    """Hash of every frozen number in `timing_study` (the hash field itself excluded). A changed rule is a new dated trial: run() refuses."""
    import hashlib
    body = {k: v for k, v in settings(cfg).items() if k != "frozen_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:16]


def fee_per_share(cfg: dict) -> float:
    L = cfg["labels"]
    return L["fee_per_contract"] / L["contract_multiplier"]


# ---------------------------------------------------------------- inputs
def load_bars(root: Path, t: str) -> pd.DataFrame | None:
    p = Path(root) / "store" / "stocks" / f"{t}.parquet"
    if not p.exists():
        return None
    b = pd.read_parquet(p)
    b["date"] = pd.to_datetime(b["date"])
    b = b.set_index("date").sort_index()
    return b[["open", "high", "low", "close", "adj_close"]].astype("float64")


def load_vix(root: Path, sid: str = "VIXCLS") -> pd.Series:
    p = Path(root) / "store" / "macro" / f"{sid}.csv"
    if not p.exists():
        return pd.Series(dtype="float64")
    d = pd.read_csv(p)
    s = pd.Series(pd.to_numeric(d.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(d.iloc[:, 0]))
    return s.dropna().sort_index()


class Chain:
    """One ticker's clean quotes. Lookups return None when a leg is missing or not two-sided: never a guess."""

    def __init__(self, df: pd.DataFrame):
        self.empty = df is None or df.empty
        self.by_day: dict = {}
        self.q: dict = {}
        if self.empty:
            return
        df = df.copy()
        df["date"], df["expiry"] = pd.to_datetime(df["date"]), pd.to_datetime(df["expiry"])
        self.by_day = {d: g for d, g in df.groupby("date")}
        for d, e, k, t, b, a in df[["date", "expiry", "strike", "type", "bid", "ask"]].itertuples(index=False):
            self.q[(d, e, float(k), t)] = (b, a)

    def last_date(self):
        return max(self.by_day) if self.by_day else None

    def expiries(self, day) -> list:
        g = self.by_day.get(day)
        return [] if g is None else sorted(g["expiry"].unique())

    def und(self, day) -> float:
        g = self.by_day.get(day)
        return float("nan") if g is None else float(g["underlying_close"].dropna().iloc[0]) if g["underlying_close"].notna().any() else float("nan")

    def pair(self, day, expiry, strike):
        c, p = self.q.get((day, expiry, float(strike), "C")), self.q.get((day, expiry, float(strike), "P"))
        if c is None or p is None or any(pd.isna(x) for x in (*c, *p)) or c[1] < c[0] or p[1] < p[0]:
            return None
        return c, p

    def atm(self, day, expiry):
        """(strike, call (bid, ask), put (bid, ask)) of the strike nearest the stock with a real two-sided quote on BOTH legs."""
        g = self.by_day.get(day)
        if g is None:
            return None
        und = self.und(day)
        if pd.isna(und):
            return None
        g = g[g["expiry"] == expiry]
        ks = sorted(g["strike"].unique(), key=lambda k: abs(k - und))
        for k in ks[:6]:
            pr = self.pair(day, expiry, k)
            if pr and pr[0][0] > 0 and pr[0][1] > pr[0][0] and pr[1][0] > 0 and pr[1][1] > pr[1][0]:
                return float(k), pr[0], pr[1]
        return None


def straddle_cost(c, p, fee: float) -> float:
    return c[1] + p[1] + 2 * fee


def straddle_exit(c, p, fee: float) -> float:
    return max(c[0] + p[0] - 2 * fee, 0.0)


def spread_pct(c, p) -> float:
    mid = (c[0] + c[1]) / 2 + (p[0] + p[1]) / 2
    return float(((c[1] - c[0]) + (p[1] - p[0])) / mid * 100) if mid > 0 else float("nan")


# ---------------------------------------------------------------- anchors
def earnings_landings(root: Path, t: str, idx: pd.DatetimeIndex) -> list[int]:
    """Index of the first session the report is public at the open (before open = same day, after close = next). Unknown timing is skipped."""
    p = Path(root) / "store" / "earnings" / f"{t}.parquet"
    if not p.exists():
        return []
    out = []
    for r in pd.read_parquet(p).itertuples():
        w = str(getattr(r, "when", "") or "").lower()
        tm = "bmo" if any(s in w for s in ("before", "bmo", "pre")) else "amc" if any(s in w for s in ("after", "amc", "post")) else None
        if tm is None:
            continue
        i = int(idx.searchsorted(pd.Timestamp(r.report_date))) + (1 if tm == "amc" else 0)
        if 0 < i < len(idx):
            out.append(i)
    return sorted(set(out))


def macro_landings(path: Path, idx: pd.DatetimeIndex) -> dict[str, list[int]]:
    d = pd.read_csv(path, comment="#")
    out: dict[str, list[int]] = {}
    for r in d.itertuples():
        i = int(idx.searchsorted(pd.Timestamp(r.date)))
        if i < len(idx) and idx[i] == pd.Timestamp(r.date) and i > 0:
            out.setdefault(str(r.event).upper(), []).append(i)
    return out


def filing_landings(root: Path, t: str, idx: pd.DatetimeIndex, S: dict) -> dict[str, list[int]]:
    p = Path(root) / "store" / "filings" / f"{t}.parquet"
    out: dict[str, list[int]] = {}
    if not p.exists():
        return out
    f = pd.read_parquet(p)
    f = f[f["form"].astype(str).str.upper().str.startswith("8-K")]
    for r in f.itertuples(index=False):
        codes = {x.strip() for x in str(r.items or "").split(",") if x.strip()}
        i = ED._known_at_open(idx, r.accepted, r.filed, tuple(S["open_hm"]))
        if i is None or i == 0:
            continue
        for cls, items in S["filing_classes"].items():
            if codes & set(items):
                out.setdefault(cls, []).append(int(i))
    return {k: sorted(set(v)) for k, v in out.items()}


# ---------------------------------------------------------------- calm filter (frozen thresholds, as-of the entry day)
def stable_flag(bars: pd.DataFrame, vix: pd.Series, day, S: dict) -> float:
    """1 = range-bound AND fear gauge calm, 0 = not, NaN = not enough history (excluded from inside AND outside)."""
    F = S["calm"]
    if day not in bars.index:
        return np.nan
    i = bars.index.get_loc(day)
    w = F["range_days"]
    rng = ((bars["high"].rolling(w).max() - bars["low"].rolling(w).min()) / bars["close"])
    hist = rng.iloc[max(0, i - F["lookback"]):i].dropna()
    v = vix[vix.index <= day]
    vh = v.iloc[-F["lookback"] - 1:-1] if len(v) else v
    if len(hist) < F["min_hist"] or len(vh) < F["min_hist"] or pd.isna(rng.iloc[i]) or v.empty or v.index[-1] != day:
        return np.nan
    return float(rng.iloc[i] <= hist.quantile(F["range_pct"]) and v.iloc[-1] <= vh.median())


# ---------------------------------------------------------------- one anchor, every arm
def run_event(chain: Chain, idx: pd.DatetimeIndex, iL: int, bars: pd.DataFrame, vix: pd.Series, S: dict, fee: float) -> tuple[list[dict], str | None]:
    """Fixed contract per comparison (B1): for each early entry k the expiry is the first one listed on THAT entry day that is `min_days_after` days
    past the anchor session; the control (entry 1 session before) buys the SAME expiry, so an arm and its control differ only in the day they buy.
    The strike is the ATM strike of each buy day. Exits: X1 = close before the anchor session, X2 = close of the anchor session.
    Entry offsets count sessions back from the anchor session. Control rows carry `ref` = the arm they belong to."""
    early = [k for k in S["offsets"] if k > 1]
    if iL - max(early) < 0 or iL >= len(idx):
        return [], "no_history"
    cutoff = idx[iL] + pd.Timedelta(days=S["min_days_after"])
    rows, any_ok = [], False
    for ref in early:
        d0 = idx[iL - ref]
        if d0 not in chain.by_day:
            rows.append({"k": ref, "ref": ref, "exit": "X2", "ret": np.nan, "reason": "no_chain_day"})
            continue
        exp = [e for e in chain.expiries(d0) if e >= cutoff]
        if not exp:
            rows.append({"k": ref, "ref": ref, "exit": "X2", "ret": np.nan, "reason": "no_expiry_after_event"})
            continue
        any_ok = True
        E = exp[0]
        for k in (ref, 1):
            d = idx[iL - k]
            a = chain.atm(d, E)
            if a is None:
                rows.append({"k": k, "ref": ref, "exit": "X2", "ret": np.nan, "reason": "no_entry_quote"})
                continue
            K, c, p = a
            cost = straddle_cost(c, p, fee)
            und = chain.und(d)
            for name, j in (("X1", iL - 1), ("X2", iL)):
                if name == "X1" and k == 1:
                    continue
                q = chain.pair(idx[j], E, K)
                ret = float((straddle_exit(*q, fee) / cost - 1) * 100) if q else np.nan
                rows.append({"k": k, "ref": ref, "exit": name, "ret": ret, "reason": None if q else "no_exit_quote", "spread_pct": spread_pct(c, p),
                             "stable": stable_flag(bars, vix, d, S), "mid_over_und": ((c[0] + c[1]) / 2 + (p[0] + p[1]) / 2) / und if und else np.nan,
                             "expiry": E, "strike": K})
    return rows, (None if any_ok else "no_expiry_after_event")


def move_pct(bars: pd.DataFrame, i: int) -> float:
    return float(abs(bars["adj_close"].iloc[i] / bars["adj_close"].iloc[i - 1] - 1) * 100)


def trailing_median_move(bars: pd.DataFrame, i: int, w: int) -> float:
    r = bars["adj_close"].pct_change().abs().iloc[max(1, i - w):i]
    return float(r.median() * 100) if len(r) >= w // 2 else float("nan")


# ---------------------------------------------------------------- block bootstrap + verdict
def boot(vals: np.ndarray, weeks: np.ndarray, reps: int, seed: int, alpha: float) -> float:
    ids = np.unique(weeks)
    rng = np.random.default_rng(seed)
    by = {w: vals[weeks == w] for w in ids}
    means = [np.concatenate([by[w] for w in rng.choice(ids, size=len(ids), replace=True)]).mean() for _ in range(reps)]
    return float(np.quantile(means, alpha))


def verdict(n: int, mean: float | None, lower: float | None, min_n: int) -> str:
    if n < min_n or mean is None:
        return "THIN"
    if lower is not None and lower > 0:
        return "GREEN"
    return "YELLOW" if mean > 0 else "RED"


def summarize(vals: pd.Series, dates: pd.Series, tickers: pd.Series, S: dict) -> dict:
    ok = vals.notna()
    v, dt, tk = vals[ok].to_numpy(dtype="float64"), pd.to_datetime(dates[ok]), tickers[ok]
    n = int(len(v))
    if n == 0:
        return {"n": 0, "mean": None, "lower": None, "verdict": "THIN", "tickers": 0, "max_share": None, "halves": 0}
    wk = dt.dt.to_period("W").astype(str).to_numpy()
    lower = boot(v, wk, S["bootstrap"]["reps"], S["bootstrap"]["seed"], S["alpha_total"] / S["claims_frozen"]) if n >= 2 else None
    mean = float(v.mean())
    shares = tk.value_counts(normalize=True)
    halves = int(len({(d.year, d.month > 6) for d in dt}))
    return {"n": n, "mean": round(mean, 3), "lower": None if lower is None else round(lower, 3),
            "verdict": verdict(n, mean, lower, S["min_n"]), "tickers": int(tk.nunique()), "max_share": round(float(shares.iloc[0]), 3), "halves": halves}


# ---------------------------------------------------------------- Earned Evidence Rating (section 3 of the assessment; every number in config)
STATES = ("proven", "early", "too_few", "no_edge")
LABEL = {"proven": "Proven", "early": "Early / Watch", "too_few": "Too few cases, info only", "no_edge": "No clear pattern yet"}
WORDS = {"proven": "Held up on data it had not seen", "early": "Looks promising, not proven",
         "too_few": "Too few cases. Shown for information.", "no_edge": "No clear pattern found so far"}


def rate(c: dict, S: dict, fresh: bool, placebo_ok: bool | None) -> dict:
    """The final state is the LOWEST any gate allows. c = claim record. Returns {state, label, words, reasons}."""
    R, why = S["rating"], []
    st = c["confirm"]
    if st["n"] < R["min_n_early"]:
        return {"state": "too_few", "label": LABEL["too_few"], "words": WORDS["too_few"], "reasons": [f"n={st['n']} (needs {R['min_n_early']})"]}
    if st["verdict"] == "RED":
        return {"state": "no_edge", "label": LABEL["no_edge"], "words": WORDS["no_edge"], "reasons": ["2025 average not above zero"]}
    state = "early"
    ok = [st["verdict"] == "GREEN", st["n"] >= R["min_n_proven"], st["tickers"] >= R["min_tickers"], (st["max_share"] or 1) <= R["max_ticker_share"],
          st["halves"] >= R["min_halves"], c.get("seen_sign_ok") is True, c.get("quote_basis") == "real", fresh, placebo_ok is True]
    names = ["lower bound above zero after costs", f"n >= {R['min_n_proven']}", f"tickers >= {R['min_tickers']}", f"no ticker above {int(R['max_ticker_share']*100)}%",
             "two half-years", "2026 same sign", "real quotes", "fresh data", "placebo shows no pattern"]
    why = [f"missing: {nm}" for nm, g in zip(names, ok) if not g]
    if all(ok):
        state = "proven"
    if not fresh and state == "proven":
        state = "early"
    return {"state": state, "label": LABEL[state], "words": WORDS[state], "reasons": why or ["all gates passed"]}


# ---------------------------------------------------------------- the study
def _year(d) -> int:
    return pd.Timestamp(d).year


def collect(root: Path, cfg: dict, tickers: list[str], log=print) -> dict:
    """Run every arm for every anchor. Returns long tables: trades (one row per event x offset x exit) and drops (counted reasons)."""
    S, fee = settings(cfg), fee_per_share(cfg)
    root = Path(root)
    vix = load_vix(root)
    start = pd.Timestamp(S["data_start"])
    trades, drops, dayrows = [], [], []
    macro_path = REPO / S["macro_file"]
    for t in tickers:
        bars = load_bars(root, t)
        if bars is None or len(bars) < 300:
            drops.append({"ticker": t, "anchor": "all", "landing": None, "reason": "no_stock_bars"})
            continue
        chain = Chain(read_options(root / "store", t, cfg, years=S["years"]))
        if chain.empty:
            drops.append({"ticker": t, "anchor": "all", "landing": None, "reason": "no_options_2024plus"})
            continue
        idx = bars.index
        anchors = {"earnings": earnings_landings(root, t, idx)}
        if t in S["macro_instruments"]:
            anchors = {k.lower(): v for k, v in macro_landings(macro_path, idx).items()}
            anchors["macro_all"] = sorted({i for v in list(anchors.values()) for i in v})
        else:
            near = {j for i in anchors["earnings"] for j in range(i - S["placebo_gap"], i + S["placebo_gap"] + 1)}
            anchors["placebo_earnings"] = sorted({i + S["placebo_shift"] for i in anchors["earnings"]
                                                  if i + S["placebo_shift"] < len(idx) and (i + S["placebo_shift"]) not in near})
        for cls, lst in anchors.items():
            for iL in lst:
                if idx[iL] < start:
                    continue
                rows, why = run_event(chain, idx, iL, bars, vix, S, fee)
                if why:
                    drops.append({"ticker": t, "anchor": cls, "landing": idx[iL], "reason": why})
                    continue
                mv, norm = move_pct(bars, iL), trailing_median_move(bars, iL - 1, S["norm_window"])
                for r in rows:
                    if r["reason"]:
                        drops.append({"ticker": t, "anchor": cls, "landing": idx[iL], "reason": f"{r['reason']}_k{r['k']}"})
                    trades.append({"ticker": t, "anchor": cls, "landing": idx[iL], "move_pct": mv, "norm_move_pct": norm, **r})
        dayrows += _day_rows(root, t, bars, chain, S, fee)
        log(f"{t}: {len(anchors.get('earnings', []))} earnings days checked")
    return {"trades": pd.DataFrame(trades), "drops": pd.DataFrame(drops), "days": pd.DataFrame(dayrows)}


def _day_rows(root: Path, t: str, bars: pd.DataFrame, chain: Chain, S: dict, fee: float) -> list[dict]:
    """Pattern 1 inputs: every session from data_start gets its size (x as-of std), the next-5 absolute move, a type, and a straddle bought at the
    close and sold `hold` sessions later (bid), on one fixed expiry rule. Controls are every `control_stride`-th session."""
    idx, r = bars.index, bars["adj_close"].pct_change()
    std60 = r.rolling(S["norm_window"]).std().shift(1)
    med60 = r.abs().rolling(S["norm_window"]).median().shift(1)
    typed = {}
    for cls, lst in filing_landings(root, t, idx, S).items():
        for i in lst:
            typed.setdefault(i, set()).add(cls)
    for i in earnings_landings(root, t, idx):
        typed.setdefault(i, set()).add("earnings")
    macro = macro_landings(REPO / S["macro_file"], idx)
    for lst in macro.values():
        for i in lst:
            typed.setdefault(i, set()).add("macro")
    prio = S["type_priority"]
    h, out = S["p1_hold"], []
    for i in range(S["norm_window"] + 2, len(idx) - h - 1):
        d = idx[i]
        if d < pd.Timestamp(S["data_start"]) or pd.isna(std60.iloc[i]) or std60.iloc[i] <= 0:
            continue
        x = abs(r.iloc[i]) / std60.iloc[i]
        big = bool(x >= S["big_x"])
        if not big and (i % S["control_stride"]):
            continue
        fwd = r.iloc[i + 1:i + h + 1]
        tp = next((c for c in prio if c in typed.get(i, ())), "untyped")
        ret, mou = np.nan, np.nan
        if d in chain.by_day:
            exps = [e for e in chain.expiries(d) if S["p1_dte"][0] <= (e - d).days <= S["p1_dte"][1]]
            if exps:
                E = min(exps, key=lambda e: abs((e - d).days - S["p1_dte"][2]))
                a = chain.atm(d, E)
                q = chain.pair(idx[i + h], E, a[0]) if a else None
                if a:
                    und = chain.und(d)
                    mou = ((a[1][0] + a[1][1]) / 2 + (a[2][0] + a[2][1]) / 2) / und if und else np.nan
                if a and q:
                    ret = (straddle_exit(*q, fee) / straddle_cost(a[1], a[2], fee) - 1) * 100
        out.append({"ticker": t, "date": d, "big": big, "type": tp, "x": float(x), "absr5": float(fwd.abs().mean() / med60.iloc[i]) if med60.iloc[i] > 0 else np.nan,
                    "cont": bool(np.sign(fwd.sum()) == np.sign(r.iloc[i])), "straddle_ret": ret,
                    "x0": float(abs(r.iloc[i]) / med60.iloc[i]) if med60.iloc[i] > 0 else np.nan,
                    "beat": float(abs(r.iloc[i]) > mou) if pd.notna(mou) else np.nan, "q": f"{d.year}Q{(d.month - 1) // 3 + 1}"})
    return out


def claims(tab: dict, cfg: dict) -> list[dict]:
    """Every claim. The `counted` ones are the S['claims_frozen'] registered comparisons (Bonferroni); the rest are descriptive splits.
    Verdict from 2025 only; 2024 discovery is descriptive; 2026 is seen."""
    S, out = settings(cfg), []
    T, D = tab["trades"], tab["days"]
    W = {2024: "discovery", 2025: "confirm", 2026: "seen"}

    def build(cid, pattern, cls, desc, df, val, basis, counted):
        rec = {"id": cid, "pattern": pattern, "class": cls, "desc": desc, "quote_basis": basis, "counted": counted}
        col = "landing" if "landing" in df else "date"
        for y, nm in W.items():
            g = df[df[col].map(_year) == y]
            rec[nm] = summarize(g[val], g[col], g["ticker"], S)
        s_, c_ = rec["seen"], rec["confirm"]
        rec["seen_sign_ok"] = bool(s_["n"] > 0 and s_["mean"] is not None and c_["mean"] is not None and np.sign(s_["mean"]) == np.sign(c_["mean"]))
        out.append(rec)

    stock = D[~D["ticker"].isin(S["macro_instruments"])] if not D.empty else D
    ordinary = D[~D["big"]] if not D.empty else D
    base = {c: ordinary.groupby(["ticker", "q"])[c].mean() for c in ("x0", "beat", "absr5", "straddle_ret")} if not D.empty else {}
    if not T.empty:
        for cls in S["anchor_classes"] + S["extra_classes"]:
            counted = cls in S["anchor_classes"]
            sub = T[T["anchor"] == cls]
            if cls in S["macro_extra"] or cls == "macro_all":
                sub = sub[sub["ticker"] == S["macro_primary"]]
            for k in S["offsets"]:
                if k == 1:
                    continue
                ctl = sub[(sub["k"] == 1) & (sub["ref"] == k) & (sub["exit"] == "X2")].set_index(["ticker", "landing"])["ret"]
                a2 = sub[(sub["k"] == k) & (sub["ref"] == k) & (sub["exit"] == "X2")].set_index(["ticker", "landing"])
                d = (a2["ret"] - ctl.reindex(a2.index)).rename("diff").reset_index().assign(stable=a2["stable"].to_numpy()).dropna(subset=["diff"])
                build(f"P3_{cls}_k{k}_X2_vs_control", 3, cls, f"Buy {k} sessions before, hold through the {cls} anchor, vs buying 1 session before (same contract)", d, "diff", "real", counted)
                if cls == "earnings":
                    for nm, flag in (("calm", 1.0), ("notcalm", 0.0)):
                        build(f"P3_{cls}_k{k}_X2_vs_control_{nm}", 3, cls, f"Same, only when the entry day was {nm} (range-bound and low fear gauge)", d[d["stable"] == flag], "diff", "real", False)
                a1 = sub[(sub["k"] == k) & (sub["ref"] == k) & (sub["exit"] == "X1")][["ticker", "landing", "ret"]].dropna()
                build(f"P3_{cls}_k{k}_X1_abs", 3, cls, f"Buy {k} sessions before, sell the close before the {cls} anchor (average after costs)", a1, "ret", "real", counted)
            e = (sub[(sub["k"] == 1) & (sub["exit"] == "X2")].sort_values("ref", ascending=False).drop_duplicates(["ticker", "landing"])
                 [["ticker", "landing", "move_pct", "norm_move_pct", "mid_over_und"]].dropna().copy())
            if len(e) and not D.empty and not cls.startswith("placebo"):
                key = [(t, f"{pd.Timestamp(l).year}Q{(pd.Timestamp(l).month - 1) // 3 + 1}") for t, l in zip(e["ticker"], e["landing"])]
                e["d_size"] = (e["move_pct"] / e["norm_move_pct"]).to_numpy() - base["x0"].reindex(key).to_numpy()
                e["d_beat"] = (e["move_pct"] / 100 > e["mid_over_und"]).astype(float).to_numpy() - base["beat"].reindex(key).to_numpy()
                build(f"P2_{cls}_size_vs_ordinary", 2, cls, f"{cls} anchor-day move, in multiples of a normal day, minus the same instrument's ordinary days that quarter", e, "d_size", "real", counted)
                build(f"P2_{cls}_beats_straddle", 2, cls, f"How often the {cls} day move beats the straddle price (upper-bound implied move, PROXY), minus ordinary days", e, "d_beat", "proxy", counted)
    if not stock.empty:
        for cls in S["p1_classes"] + S["p1_extra"]:
            g = stock[stock["big"] & (stock["type"] == cls)].copy()
            if g.empty:
                continue
            key = list(zip(g["ticker"], g["q"]))
            g["d_abs"] = g["absr5"].to_numpy() - base["absr5"].reindex(key).to_numpy()
            g["d_ret"] = g["straddle_ret"].to_numpy() - base["straddle_ret"].reindex(key).to_numpy()
            counted = cls in S["p1_classes"]
            build(f"P1_{cls}_next5_absmove", 1, cls, f"After a big {cls} day: next-5-session average |move| minus the same stock's ordinary days that quarter", g, "d_abs", "real", counted)
            build(f"P1_{cls}_straddle5", 1, cls, f"After a big {cls} day: straddle bought at the close, sold 5 sessions later, minus ordinary days that quarter", g, "d_ret", "real", counted)
    return out


def placebo_ok(c: dict, by_id: dict) -> bool | None:
    """Gate (e): the pseudo-anchor twin of a P3 earnings claim must show no pattern (not GREEN) on at least min_n cases. P1/P2 carry their own ordinary-day control."""
    if c["pattern"] != 3 or c["class"] != "earnings":
        return True
    twin = by_id.get(c["id"].replace("_earnings_", "_placebo_earnings_"))
    if twin is None or twin["confirm"]["n"] < 30:
        return None
    return twin["confirm"]["verdict"] != "GREEN"


def run(root: Path, cfg: dict, tickers: list[str], as_of: str | None = None, log=print) -> dict:
    S = settings(cfg)
    if S.get("frozen_hash") != config_hash(cfg):
        raise SystemExit(f"timing_study config differs from the frozen hash {S.get('frozen_hash')} (now {config_hash(cfg)}): a changed rule is a new dated trial, not a re-run")
    tab = collect(root, cfg, tickers, log)
    cl = claims(tab, cfg)
    last = max([c for c in (Chain(read_options(Path(root) / "store", t, cfg, years=S["years"][-1:])).last_date() for t in tickers[:6]) if c is not None], default=None)
    asof = pd.Timestamp(as_of) if as_of else pd.Timestamp.today().normalize()
    fresh = bool(last is not None and len(pd.bdate_range(last, asof)) - 1 <= S["fresh_sessions"])
    by_id = {c["id"]: c for c in cl}
    for c in cl:
        c["rating"] = rate(c, S, fresh, placebo_ok(c, by_id))
    res = {"as_of": str(asof.date()), "last_chain": None if last is None else str(last.date()), "fresh": fresh, "claims": cl,
           "drops": tab["drops"]["reason"].value_counts().to_dict() if not tab["drops"].empty else {}, "n_claims": len(cl),
           "n_counted": sum(1 for c in cl if c["counted"])}
    out = Path(root) / S["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "timing_results.json").write_text(json.dumps(res, indent=1, default=str))
    tab["trades"].to_parquet(out / "timing_trades.parquet") if not tab["trades"].empty else None
    tab["days"].to_parquet(out / "timing_days.parquet") if not tab["days"].empty else None
    (out / "timing_report.md").write_text(report_md(res, S))
    return res


def report_md(res: dict, S: dict) -> str:
    f = lambda v: "-" if v is None else v
    L = ["# Timing study (measurement only; ask in, bid out, fees in)", "",
         f"As of {res['as_of']}; newest chain {res['last_chain']}; fresh = {res['fresh']}. Verdict from 2025 only (confirmatory); 2024 discovery and 2026 seen are descriptive.",
         f"Claims frozen: {S['claims_frozen']} (alpha_each = {S['alpha_total']}/{S['claims_frozen']}). Dropped cases by reason: {res['drops']}", "",
         "| claim | class | 2024 n / avg | 2025 n / avg / lower | verdict | 2026 n / avg | rating | why not higher |", "|---|---|---|---|---|---|---|---|"]
    for c in res["claims"]:
        a, b, s = c["discovery"], c["confirm"], c["seen"]
        L.append(f"| {c['id']} | {c['class']} | {a['n']} / {f(a['mean'])} | {b['n']} / {f(b['mean'])} / {f(b['lower'])} | {b['verdict']} | {s['n']} / {f(s['mean'])} | "
                 f"{c['rating']['label']} | {'; '.join(c['rating']['reasons'][:3])} |")
    return "\n".join(L) + "\n"
