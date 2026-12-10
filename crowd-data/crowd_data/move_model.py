"""Split brain (dial `move_model`, default off; options-trader review rec 1).

Step 1 learns the STOCK: for every ticker-day with an option chain, how big was the move over the next H trading
days compared with the move the options priced in? z = ln(S[t+H] / S[t]) / (ATM IV x sqrt(H / 252)).
|z| > 1 means the stock beat the implied move. z is unit-free, so one pooled model learns from every ticker and
every day (far more rows than the rule-signal labels, and no bid/ask noise).

Step 2 is arithmetic, not learning: draw z from the model (predicted centre + spread x the training residuals),
turn each draw into a stock price at the check-in day, and price the ticket's contract there with Black-Scholes
at the same IV, minus the exit haircut and fee. The share of draws above cost = chance of profit; at 2x cost =
chance of a double (at the check-in day, not path by path: the label's own stop/target can fire earlier).

Judged walk-forward against counted odds on the same rule-signal labels (Brier, AUC). Reported only: tickets keep
counted odds until emci decides otherwise.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline

from .clean_options import read_options
from .pricing import bs_price
from .features import STOCK_FEATURES, VOL_FEATURES, atm_iv_series, stock_features, vol_features, vol_settings
from .train_baseline import DropEmptyColumns

# earnings_in_life belongs to one contract, not to a stock-day; days_to_earnings carries the same news.
MOVE_FEATURES = STOCK_FEATURES + ["iv_atm"] + [f for f in VOL_FEATURES if f != "earnings_in_life"]


def settings(cfg: dict) -> dict:
    return cfg.get("move_model") or {}


def enabled(cfg: dict) -> bool:
    return bool(settings(cfg).get("enabled"))


# ---------------- step 1: stock-move rows ----------------

def ticker_rows(ticker: str, stock: pd.DataFrame, options: pd.DataFrame, cfg: dict,
                earnings: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per chain day: features known at that close, plus z_H and end_H (date the move is known)."""
    M = settings(cfg)
    stock = stock.assign(date=pd.to_datetime(stock["date"])).sort_values("date").reset_index(drop=True)
    if options.empty or stock.empty:
        return pd.DataFrame()
    feats = stock_features(stock).set_index("date")
    raw = stock.set_index("date")["close"]
    adj = stock["adj_close"].to_numpy(dtype="float64")
    pos = {d: i for i, d in enumerate(stock["date"])}
    by_day = dict(tuple(options.groupby("date")))
    und_of = lambda d: raw.get(d)
    ivs = atm_iv_series(by_day, und_of, vol_settings(cfg)["target_dte"])
    rows = []
    for d in sorted(by_day)[::max(int(M["day_stride"]), 1)]:
        i, iv = pos.get(d), ivs.get(d, np.nan)
        if i is None or pd.isna(iv) or iv < M["min_iv"]:
            continue
        row = {"ticker": ticker, "date": d, "iv_atm": iv}
        row.update({f: feats[f].get(d, np.nan) for f in STOCK_FEATURES})
        vf = vol_features(by_day[d], raw.get(d), d, ivs, feats["realized_vol_20"].get(d, np.nan), earnings, cfg)
        row.update({k: vf[k] for k in MOVE_FEATURES if k in vf})
        for h in M["horizons"]:
            ok = i + h < len(adj)
            row[f"z_{h}"] = np.log(adj[i + h] / adj[i]) / (iv * np.sqrt(h / 252)) if ok else np.nan
            row[f"end_{h}"] = stock["date"].iloc[i + h] if ok else pd.NaT
        rows.append(row)
    return pd.DataFrame(rows)


def build_rows(cfg: dict, data_root, tickers: list[str], log=print) -> pd.DataFrame:
    from .progress import Progress
    store = data_root / "store"
    frames = []
    prog = Progress(len(tickers), "split brain rows", log)
    for t in tickers:
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            prog.done_one(f"{t}: no stock prices, skipped")
            continue
        opts = read_options(store, t, cfg)
        ep = store / "earnings" / f"{t}.parquet"
        df = ticker_rows(t, pd.read_parquet(sp), opts, cfg, pd.read_parquet(ep) if ep.exists() else None)
        prog.done_one(f"{t}: {len(df)} stock-move rows")
        if len(df):
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


# ---------------- the model: centre + spread + residual shape ----------------

def _reg(M: dict, seed: int):
    b = M["boosting"]
    return make_pipeline(DropEmptyColumns(), HistGradientBoostingRegressor(
        random_state=seed, max_depth=b["max_depth"], max_iter=b["max_iter"], learning_rate=b["learning_rate"],
        min_samples_leaf=b["min_samples_leaf"], l2_regularization=b["l2_regularization"]))


class MoveModel:
    """z ~ centre(x) + spread(x) x e, e drawn from the training rows' standardised residuals."""

    def __init__(self, cfg: dict):
        self.M, self.seed = settings(cfg), cfg["model"]["random_seed"]

    def fit(self, X: pd.DataFrame, z: pd.Series):
        X = X.reindex(columns=MOVE_FEATURES).astype("float64")
        z = z.to_numpy(dtype="float64")
        self.centre = _reg(self.M, self.seed).fit(X, z)
        mu = self.centre.predict(X)
        self.spread = _reg(self.M, self.seed).fit(X, np.abs(z - mu))
        s = np.maximum(self.spread.predict(X), self.M["min_spread"])
        e = (z - mu) / s
        rng = np.random.default_rng(self.seed)
        self.e = rng.choice(e, size=min(len(e), int(self.M["max_residuals"])), replace=False)
        return self

    def draws(self, X: pd.DataFrame) -> np.ndarray:
        """(rows, draws) matrix of z."""
        X = X.reindex(columns=MOVE_FEATURES).astype("float64")
        mu = self.centre.predict(X)
        s = np.maximum(self.spread.predict(X), self.M["min_spread"])
        return mu[:, None] + s[:, None] * self.e[None, :]


# ---------------- step 2: pricing math ----------------

def horizon_for(dte: float, cfg: dict) -> int:
    """Check-in day: the label's time-out (fraction of days to expiry), in trading days, snapped to a horizon."""
    cal = dte * cfg["labels"]["timeout_fraction_of_dte"]
    td = cal * 252 / 365
    return min(settings(cfg)["horizons"], key=lambda h: abs(h - td))


def option_odds(z: np.ndarray, S0: float, K: float, days_to_expiry: float, iv: float, kind: str, cost: float,
                h: int, cfg: dict) -> tuple[float, float]:
    """(chance of profit, chance of a double) at the check-in day, from z draws for one ticket."""
    M, L = settings(cfg), cfg["labels"]
    fee = L["fee_per_contract"] / L["contract_multiplier"]
    S_h = S0 * np.exp(z * iv * np.sqrt(h / 252))
    T = days_to_expiry / 365 - h / 252
    value = bs_price(S_h, K, T, iv, kind, M["rate"]) * (1 - M["exit_haircut_pct"] / 100) - fee
    return float((value > cost).mean()), float((value >= cost * L["target_multiple"]).mean())


# ---------------- walk-forward judge ----------------

def _usable_rows(rows: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    w = pd.Timestamp(cfg["training"]["window_start"])
    return rows[(pd.to_datetime(rows["date"]) >= w)].copy() if len(rows) else rows


def _score(p, y) -> dict:
    p, y = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6), np.asarray(y, int)
    return {"n": int(len(y)), "brier": round(float(brier_score_loss(y, p)), 4),
            "auc": round(float(roc_auc_score(y, p)), 4) if len(set(y)) == 2 else None,
            "stated_avg_pct": round(100 * float(p.mean()), 1), "happened_pct": round(100 * float(y.mean()), 1)}


def run(rows: pd.DataFrame, labels: pd.DataFrame, tiers: pd.DataFrame, stock_close: dict, cfg: dict,
        log=print) -> dict:
    """stock_close: ticker -> Series(date -> raw close) for the label entry prices.
    Returns {"horizons": {h: move scores}, "buckets": {bucket: {engine: scores}}, "folds": [...]}"""
    from .model_suite import _counted, folds, usable
    M = settings(cfg)
    hold = pd.Timestamp(cfg["training"]["holdout_start"])
    rows = _usable_rows(rows, cfg)
    lab = usable(labels, tiers, cfg) if len(labels) else labels
    full = set(tiers.loc[tiers["tier"] == "FULL", "ticker"])
    rows = rows[rows["ticker"].isin(full)] if len(rows) else rows
    out = {"horizons": {}, "buckets": {}, "folds": []}
    move = {h: {"mu": [], "z": [], "p_beat": []} for h in M["horizons"]}
    bucket = {b: {"y": [], "y2": [], "counted": [], "move_profit": [], "move_double": []}
              for b in cfg["labels"]["buckets"]}
    from .progress import Progress
    fold_list = list(folds(lab, cfg))
    prog = Progress(len(fold_list), "split brain test years", log)
    for start, tr_lab, te_lab in fold_list:
        prog.starting(f"test year from {start.date()}")
        end = min(start + pd.DateOffset(months=cfg["model"]["suite"]["fold_months"]), hold)
        models = {}
        for h in M["horizons"]:
            ok = rows[f"z_{h}"].notna() & (pd.to_datetime(rows[f"end_{h}"]) < hold)
            tr = rows[ok & (pd.to_datetime(rows[f"end_{h}"]) < start)]
            te = rows[ok & (pd.to_datetime(rows["date"]) >= start) & (pd.to_datetime(rows["date"]) < end)]
            if len(tr) < M["min_train_rows"]:
                continue
            models[h] = MoveModel(cfg).fit(tr, tr[f"z_{h}"])
            if len(te):
                zd = models[h].draws(te)
                move[h]["mu"].append(zd.mean(axis=1))
                move[h]["z"].append(te[f"z_{h}"].to_numpy())
                move[h]["p_beat"].append((np.abs(zd) > 1).mean(axis=1))
        if not models:
            continue
        out["folds"].append(str(start.date()))
        for b in cfg["labels"]["buckets"]:
            tb, te = tr_lab[tr_lab["bucket"] == b], te_lab[te_lab["bucket"] == b]
            if te.empty or tb.empty:
                continue
            counted = _counted(tb, te, cfg, shrink=False)
            for (_, r), c in zip(te.iterrows(), counted):
                S0 = stock_close.get(r["ticker"], pd.Series(dtype=float)).get(pd.Timestamp(r["entry_date"]))
                dte = (pd.Timestamp(r["expiry"]) - pd.Timestamp(r["entry_date"])).days
                h = horizon_for(dte, cfg)
                if h not in models or S0 is None or pd.isna(S0) or pd.isna(r.get("iv_atm")) or r["iv_atm"] <= 0:
                    continue
                z = models[h].draws(pd.DataFrame([r]))[0]
                p1, p2 = option_odds(z, float(S0), float(r["strike"]), dte, float(r["iv_atm"]),
                                     r["direction"], float(r["entry_cost"]), h, cfg)
                bk = bucket[b]
                bk["y"].append(int(r["return_pct"] > 0))
                bk["y2"].append(int(r["outcome"] == "target"))
                bk["counted"].append(c)
                bk["move_profit"].append(p1)
                bk["move_double"].append(p2)
    for h, m in move.items():
        if not m["z"]:
            continue
        z, mu, pb = (np.concatenate(m[k]) for k in ("z", "mu", "p_beat"))
        out["horizons"][h] = {"n": int(len(z)), "centre_vs_actual_corr": round(float(np.corrcoef(mu, z)[0, 1]), 4)
                              if len(z) > 2 else None,
                              "beat_implied": _score(pb, (np.abs(z) > 1).astype(int)),
                              "direction_auc": round(float(roc_auc_score((z > 0).astype(int), mu)), 4)
                              if len(set(z > 0)) == 2 else None}
    for b, d in bucket.items():
        if not d["y"]:
            continue
        counted, move_p = _score(d["counted"], d["y"]), _score(d["move_profit"], d["y"])
        move_p["brier_skill_vs_counted"] = round(1 - move_p["brier"] / counted["brier"], 4)
        out["buckets"][b] = {"counted (profit)": counted, "split brain (profit)": move_p,
                             "split brain (double, at check-in)": _score(d["move_double"], d["y2"])}
    return out


def to_markdown(res: dict, cfg: dict) -> str:
    s = cfg["model"]["suite"]
    lines = ["# Split brain: stock move vs implied move, then pricing math (walk-forward)", "",
             "Step 1 predicts the stock's move in units of the move the options priced in (|z| > 1 = beat it). "
             "Step 2 prices each rule-signal ticket at its check-in day with Black-Scholes at the same IV. "
             "Report only: tickets keep counted odds. Not a claim.", "",
             f"Folds: {', '.join(res['folds']) or 'none (too few rows)'}", "", "## Step 1: the stock move", "",
             "| Horizon (trading days) | Rows | Centre vs actual (corr) | Direction AUC | Beat-implied AUC | "
             "Said beat % | Happened % |", "|---|---|---|---|---|---|---|"]
    for h, m in res["horizons"].items():
        b = m["beat_implied"]
        lines.append(f"| {h} | {m['n']} | {m['centre_vs_actual_corr']} | {m['direction_auc']} | {b['auc']} | "
                     f"{b['stated_avg_pct']} | {b['happened_pct']} |")
    lines += ["", "## Step 2: option odds on the rule-signal tickets", "",
              "| Bucket | Engine | n | Brier | AUC | Said % | Happened % | Brier skill vs counted |",
              "|---|---|---|---|---|---|---|---|"]
    for bk, engines in res["buckets"].items():
        for name, m in engines.items():
            skill = m.get("brier_skill_vs_counted")
            lines.append(f"| {bk} | {name} | {m['n']} | {m['brier']} | {m['auc']} | {m['stated_avg_pct']} | "
                         f"{m['happened_pct']} | {'' if skill is None else f'{skill:+.1%}'} |")
    lines += ["", f"The split brain would only be worth wiring into tickets if its Brier skill beats counted odds "
              f"by {s['min_brier_skill']:.0%} or more on these unseen years (same bar as the model suite)."]
    return "\n".join(lines) + "\n"
