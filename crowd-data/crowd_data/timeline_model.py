"""Pooled timeline-state model (emci 2026-12-11; pre-registered in docs/plans/driver-lab/TIMELINE-MODEL-PREREG.md before any result).
One row per ticker-day. Features = decaying news pressure per sign and per pool (partial pooling), anchors, quiet z, volume, surprise,
SMH regime. Label = next-5-session abnormal return in x-normal units. Additive (logistic + ridge) so each prediction splits into
per-feature contributions. Scored on a time split against coin flip, base rate and counted odds. Paper only, $0, no AI."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import event_objects as EO
from . import timelines as TL

OTHER = ["since_last", "to_next_earn", "recent_move_x", "volume_x", "surprise", "surprise_missing", "iv_pct", "iv_missing", "semis_up", "rel20"]


TALK = ["talk_n", "talk_only", "talk_missing", "buy_pct", "reco_missing"]
MOOD = ["iv_runup", "iv_runup_missing", "pcr", "pcr_missing", "filing_burst", "novelty_first"]
INTER = {"bad_x_fear": lambda d: d["bad_p"] * d["_fear"], "good_x_calm": lambda d: d["good_p"] * (1 - d["_fear"]),
         "net_x_fear": lambda d: d["net_dose"] * d["_fear"], "bad_x_storm": lambda d: d["bad_p"] * d["storm"],
         "net_x_sector": lambda d: d["net_dose"] * (d["semis_up"] - 0.5) * 2}


def settings(cfg: dict) -> dict:
    return cfg["driver_lab"]["timeline_model"]


def asof_base(day: pd.DataFrame, quiet_abs: pd.Series, horizon: int, min_obs: int) -> pd.Series:
    """Expanding per-ticker move scale: at session j the mean |abnormal move| of QUIET days up to session j - horizon (so a label that is still open never feeds the scale).
    Fewer than min_obs quiet days = NaN (the row's scaled columns are then missing, never filled)."""
    dates = pd.DatetimeIndex(day["date"])
    q = quiet_abs.reindex(dates)
    cnt = q.notna().astype(float).cumsum().shift(horizon)
    tot = q.fillna(0.0).cumsum().shift(horizon)
    out = (tot / cnt).where(cnt >= min_obs)
    out.index = dates
    return out


def dataset(t: str, day: pd.DataFrame, base: float, objs_t: pd.DataFrame, vx: pd.Series, earn: pd.DataFrame | None,
            reg: pd.DataFrame, cfg: dict, ivp: pd.Series | None = None, extras: dict | None = None, asof: bool = False) -> pd.DataFrame:
    """asof=True: base is an expanding Series (earlier quiet days only) and the news decay days are the frozen priors, nothing measured on later years."""
    S, T = settings(cfg), TL.settings(cfg)
    n = len(day)
    scalar = not isinstance(base, pd.Series)
    if n < 60 or base is None or (scalar and not base > 0):
        return pd.DataFrame()
    bvec = np.full(n, float(base)) if scalar else base.reindex(pd.DatetimeIndex(day["date"])).to_numpy(dtype="float64")
    dec, extra = ({} if asof else T["decay_days"]), T["stack_extra"]
    abn = day["abn"].to_numpy(dtype="float64")
    items, seen = [], {}
    for r in objs_t.sort_values("i").itertuples(index=False):
        if pd.isna(r.i) or pd.isna(r.grade):
            continue
        good = r.tier == "good"
        d = int(dec[r.pool]) if r.pool in dec else int(S["prior_decay"]["good" if good else "bad"])   # measured first, emci prior as fallback
        w = S["novelty_weight"] if (r.pool in seen and int(r.i) - seen[r.pool] <= S["novelty_days"]) else 1.0
        seen[r.pool] = int(r.i)
        items.append((int(r.i), float(r.grade) / 10.0 * w, d, r.pool, good, r.tier))
    out = {"ticker": t, "date": day["date"].to_numpy()}
    gp = TL._side_pressure(n, [(i, m, d) for i, m, d, _, g, _ in items if g], extra)
    bp = TL._side_pressure(n, [(i, m, d) for i, m, d, _, g, _ in items if not g], extra)
    out["good_p"], out["bad_p"], out["net_dose"] = gp, bp, gp - bp       # net dose: antidote (good) minus poison (bad)
    for pool in sorted({p for _, _, _, p, _, _ in items}):
        out[f"p_{pool}"] = TL._side_pressure(n, [(i, m, d) for i, m, d, p, _, _ in items if p == pool], extra)
    last = np.full(n, 20.0)
    lastkey = np.full(n, None, dtype=object)
    ev_i = sorted(items, key=lambda x: x[0])
    for i, _, _, pool, _, tier in ev_i:
        for k in range(0, 5):
            if i + k < n:
                lastkey[i + k] = (pool, tier)
        for k in range(0, 20):
            if i + k < n:
                last[i + k] = min(last[i + k], k)
    out["since_last"], out["last_key"] = last, lastkey
    dates = pd.DatetimeIndex(day["date"])
    if earn is not None and len(earn):
        ed = pd.to_datetime(earn["report_date"]).dropna().sort_values().to_numpy()
        pos = np.searchsorted(ed, dates.to_numpy(), side="right")
        nxt = np.where(pos < len(ed), (ed[np.minimum(pos, len(ed) - 1)] - dates.to_numpy()).astype("timedelta64[D]").astype(float), 99.0)
        out["to_next_earn"] = np.minimum(nxt / 1.4, 30.0)
        e = earn.assign(report_date=pd.to_datetime(earn["report_date"])).dropna(subset=["report_date"]).sort_values("report_date")
        sp = pd.merge_asof(pd.DataFrame({"date": dates}), e[["report_date", "surprise_pct"]], left_on="date", right_on="report_date",
                           direction="backward", tolerance=pd.Timedelta(days=100))["surprise_pct"]
        out["surprise_missing"] = sp.isna().astype(float).to_numpy()
        out["surprise"] = sp.fillna(0.0).clip(-50, 50).to_numpy()
    else:
        out["to_next_earn"], out["surprise"], out["surprise_missing"] = np.full(n, 30.0), np.zeros(n), np.ones(n)
    recent_gr = np.full(n, 10**6)
    for i, _, _, pool, g, _ in items:
        if g and pool == "GOOD_RESULTS":
            for k in range(0, S["surprise_residual_days"] + 1):
                if i + k < n:
                    recent_gr[i + k] = min(recent_gr[i + k], k)
    covered = recent_gr <= S["surprise_residual_days"]            # the good-results tag already carries the surprise: it enters once
    out["surprise"] = np.where(covered, 0.0, out["surprise"])
    out["surprise_missing"] = np.where(covered, 0.0, out["surprise_missing"])
    ivs = ivp.reindex(dates.values) if ivp is not None and len(ivp) else pd.Series(np.nan, index=dates.values)
    out["iv_missing"] = ivs.isna().astype(float).to_numpy()
    out["iv_pct"] = ivs.fillna(0.0).to_numpy()
    ex = extras or {}
    M = S.get("mood", {})
    iv = ex.get("iv_atm")
    iv = pd.Series(np.nan, index=dates.values) if iv is None else iv.reindex(dates.values)
    ivv = iv.to_numpy(dtype="float64")
    back = int(M.get("iv_runup_days", 10))
    runup = np.full(n, np.nan)
    for j in range(back, n):
        if np.isfinite(ivv[j]) and np.isfinite(ivv[j - back]) and ivv[j - back] > 0:
            runup[j] = ivv[j] / ivv[j - back] - 1.0
    near = out["to_next_earn"] <= int(M.get("iv_runup_window", 10))
    ok_ru = np.isfinite(runup) & near                     # only the run-up INTO an anchor counts
    out["iv_runup_missing"] = (~ok_ru).astype(float)
    out["iv_runup"] = np.where(ok_ru, np.clip(runup, -1, 2), 0.0)
    pc = ex.get("pcr")
    pcs = pd.Series(np.nan, index=dates.values) if pc is None else pc.reindex(dates.values)
    out["pcr_missing"] = pcs.isna().astype(float).to_numpy()
    out["pcr"] = np.log(pcs.clip(0.05, 20)).fillna(0.0).to_numpy()
    fd = ex.get("filed")
    if fd is not None and len(fd):
        counts = pd.Series(1.0, index=pd.DatetimeIndex(fd)).groupby(level=0).sum().reindex(dates, fill_value=0.0)
        out["filing_burst"] = counts.rolling(int(M.get("filing_burst_days", 5)), min_periods=1).sum().clip(0, 10).to_numpy()
        out["fil_have"] = np.ones(n)
    else:
        out["filing_burst"], out["fil_have"] = np.zeros(n), np.zeros(n)
    nov = np.zeros(n)
    firsts = {}
    for i, _, _, pool, _, _ in sorted(items, key=lambda x: x[0]):
        if pool not in firsts:
            firsts[pool] = i
    for pool, i in firsts.items():
        for k in range(int(M.get("novelty_days", 5))):
            if i + k < n:
                nov[i + k] = 1.0
    out["novelty_first"] = nov
    tk = ex.get("talk")
    for c, dflt in (("talk_n", 0.0), ("talk_only", 0.0), ("talk_missing", 1.0), ("buy_pct", 0.0), ("reco_missing", 1.0)):
        out[c] = (tk[c].reindex(dates).fillna(dflt).to_numpy() if tk is not None and len(tk) else np.full(n, dflt))
    out["vol_have"] = np.full(n, 1.0 if len(vx) else 0.0)
    out["paper_vs_talk"] = np.full(n, np.nan)                       # slot for the paper-vs-talk tag; empty until it is built
    out["recent_move_x"] = (pd.Series(np.abs(abn)).rolling(5, min_periods=3).mean().to_numpy() / bvec)
    out["volume_x"] = (vx.reindex(dates.values).fillna(1.0).clip(0, 8).to_numpy() if len(vx) else np.ones(n))
    h = S["horizon"]
    fwd = np.full(n, np.nan)
    for j in range(n - h):
        w = abn[j + 1:j + h + 1]
        if np.isfinite(w).all():
            fwd[j] = w.sum() / bvec[j]
    out["y"] = fwd
    df = pd.DataFrame(out)
    if len(reg):
        r = reg.rename(columns={"date": "date"})[["date", "semis_up", "rel20"]].copy()
        r["semis_up"] = r["semis_up"].astype("float64")
        df = df.merge(r, on="date", how="left")
    for c in ("semis_up", "rel20"):
        if c not in df:
            df[c] = np.nan
    df["semis_up"], df["rel20"] = df["semis_up"].fillna(0.5), df["rel20"].fillna(0.0).clip(-30, 30)
    df["recent_move_x"] = df["recent_move_x"].fillna(1.0).clip(0, 10)
    return df


def _loss(p, y):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def _design(df, pool_cols, scale_pool, mu=None, sd=None, extra=()):
    cols = ["good_p", "bad_p", "net_dose"] + pool_cols + OTHER + list(extra)
    X = df.reindex(columns=cols).fillna(0.0).to_numpy(dtype="float64")
    k = 3 + len(pool_cols)
    if mu is None:
        mu, sd = X[:, k:].mean(0), X[:, k:].std(0)
        sd[sd == 0] = 1.0
    X[:, k:] = (X[:, k:] - mu) / sd
    X[:, 3:k] *= scale_pool
    return X, cols, mu, sd


def build_table(cfg: dict, frames: dict, aux: dict, objs: pd.DataFrame, reg: pd.DataFrame, names: list[str] | None = None,
                blocks: pd.DataFrame | None = None, cellx: dict | None = None, asof: bool = False):
    """The ticker-day cell table: every factor is a column here and the model reads only from it. cellx[t] = per-ticker frame (date + extra
    factor columns from day_cells) merged by date. Returns (df, block column names)."""
    S = settings(cfg)
    ds = []
    for t, (day, base) in frames.items():
        if names is not None and t not in names:
            continue
        if t not in aux:
            continue
        d = dataset(t, day, base, objs[(objs["ticker"] == t) & (objs["era"] == "ai_race")], aux[t][0], aux[t][2], reg, cfg, aux[t][1],
                    {"iv_atm": day.set_index("date")["iv_atm"] if "iv_atm" in day else None, "pcr": aux[t][3] if len(aux[t]) > 3 else None, "filed": aux[t][4] if len(aux[t]) > 4 else None,
                     "talk": aux[t][5] if len(aux[t]) > 5 else None}, asof=asof)      # headlines + analyst Buy %: this key was missing, so every table row had talk_missing=1 / reco_missing=1
        if len(d):
            if cellx and t in cellx:
                d = d.merge(cellx[t], on="date", how="left")
            ds.append(d)
    if not ds:
        return pd.DataFrame(), []
    df = pd.concat(ds, ignore_index=True)
    df = df[df["date"] >= pd.Timestamp(S["train_start"])].reset_index(drop=True)
    blk_cols = []
    if blocks is not None and len(blocks):
        blk_cols = [c for c in blocks.columns if c != "date"]
        df = df.merge(blocks, on="date", how="left")
        for c in blk_cols:
            df[c] = df[c].fillna(0.0)
    df["storm"] = df[blk_cols].max(axis=1) if blk_cols else 0.0
    df["_fear"] = np.where(df["iv_missing"] == 0, df["iv_pct"], 0.5)
    for k, f in INTER.items():
        df[k] = f(df)
    return df, blk_cols


def prepare_cells(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Fill the cell-table factor columns for the model: raw values stay NaN in the table; here missing = 0 with its flag, layer dummies, frozen interactions."""
    C4 = settings(cfg)["cells"]
    d = df.copy()
    for c in ("log_mcap", "prevol20", "momentum20", "beta_smh", "spill", "chain_step", "chain_recent", "cone_p50_d5"):
        if c not in d:
            d[c] = np.nan
    d["size_missing"] = d["log_mcap"].isna().astype(float)
    d["cone_missing"] = d["cone_p50_d5"].isna().astype(float)
    for c, lo, hi in (("log_mcap", 0, 10), ("prevol20", 0, 20), ("momentum20", -60, 60), ("beta_smh", -3, 5), ("spill", -3, 3), ("cone_p50_d5", -30, 30)):
        d[c] = d[c].fillna(0.0).clip(lo, hi)
    d["chain_step"] = d["chain_step"].fillna(0.0)
    d["chain_recent"] = d["chain_recent"].fillna(float(C4["chain_horizon_sessions"])).clip(0, C4["chain_horizon_sessions"])
    d["founder_led"] = d["founder_led"].fillna(0.0) if "founder_led" in d else 0.0
    if C4.get("layer_dummies") and "layer" in d:
        for L in sorted(x for x in d["layer"].dropna().unique() if x != "unavailable"):
            d[f"layer_{L}"] = (d["layer"] == L).astype(float)
    d["net_x_prevol"] = d["net_dose"] * d["prevol20"]
    d["bad_x_small"] = d["bad_p"] * ((d["size_missing"] == 0) & (d["log_mcap"] < np.log10(settings(cfg)["cells"].get("small_usd_b", 10)))).astype(float)
    d["spill_x_fear"] = d["spill"] * d["_fear"]
    return d


def run(cfg: dict, frames: dict, aux: dict, objs: pd.DataFrame, reg: pd.DataFrame, names: list[str] | None = None,
        blocks: pd.DataFrame | None = None, mood: bool = False, talk: bool = False, use_cells: bool = False, cellx: dict | None = None) -> dict:
    from sklearn.linear_model import LogisticRegression, Ridge
    S = settings(cfg)
    df, blk_cols = build_table(cfg, frames, aux, objs, reg, names, blocks, cellx)
    if df.empty:
        return {"rating": "red", "why": "no rows to model", "n_train": 0, "n_test": 0}
    cell_cols = []
    if use_cells and "log_mcap" in df:
        C4 = S["cells"]
        df = prepare_cells(df, cfg)
        cell_cols = [c for c in C4["features"] if c in df] + [c for c in df.columns if c.startswith("layer_")] + [k for k in C4["interactions"] if k in df]
    cover = {"fear_iv_percentile": float((df["iv_missing"] == 0).mean()), "put_call_ratio": float((df["pcr_missing"] == 0).mean()),
             "iv_runup_into_anchor": float((df["iv_runup_missing"] == 0).mean()), "abnormal_volume": float(df["vol_have"].mean()),
             "filing_bursts": float(df["fil_have"].mean()), "sector_mood": float(df["semis_up"].ne(0.5).mean()),
             "talk_headlines": float((df["talk_missing"] == 0).mean()), "analyst_buy_pct": float((df["reco_missing"] == 0).mean()),
             "storm_days": float((df["storm"] > 0).mean()), "novelty_first_days": float((df["novelty_first"] > 0).mean())}
    pool_cols = sorted(c for c in df.columns if c.startswith("p_"))
    RB_min = cfg["driver_lab"].get("regime_blocks", {}).get("min_train_days_for_covariate", 60)
    used_cov = set()
    scale_pool = 1.0 / np.sqrt(S["pool_penalty_x"])
    test_start, gap = pd.Timestamp(S["test_start"]), pd.Timedelta(days=int(S["embargo_sessions"] * 1.45))
    test = df[(df["date"] >= test_start) & df["y"].notna()]
    if test.empty or df[(df["date"] <= pd.Timestamp(S["train_end"]) - gap) & df["y"].notna()].empty:
        return {"rating": "red", "why": "no train or no test rows", "n_train": 0, "n_test": int(len(test))}
    quarters = sorted(set(test["date"].dt.to_period("Q")))
    P, Pc, Pb, Pk, Y, SZ, SZhat, KEY, BL = [], [], [], [], [], [], [], [], []
    lat = {}
    for q in quarters:
        qs, qe = q.start_time, q.end_time
        tr = df[(df["date"] <= qs - gap) & df["y"].notna()]
        te = test[(test["date"] >= qs) & (test["date"] <= qe)]
        if len(tr) < 200 or te.empty:
            continue
        extra = [c for c in blk_cols if tr[c].sum() >= RB_min]       # a block flag enters only with 60+ training sessions
        used_cov.update(extra)
        if mood:
            extra = extra + (TALK if talk else []) + MOOD + [k for k in settings(cfg)["mood"]["interactions"]] + (["storm"] if tr["storm"].sum() >= RB_min else [])
        if use_cells:
            extra = extra + (TALK if talk else []) + MOOD + [k for k in settings(cfg)["mood"]["interactions"]] + (["storm"] if tr["storm"].sum() >= RB_min else []) + cell_cols
        Xtr, cols, mu, sd = _design(tr, pool_cols, scale_pool, extra=extra)
        ytr = (tr["y"] > 0).astype(int).to_numpy()
        clf = LogisticRegression(C=S["C"], max_iter=500).fit(Xtr, ytr)
        reg_m = Ridge(alpha=S["ridge_alpha"]).fit(Xtr, tr["y"].clip(-8, 8).to_numpy())
        Xte, _, _, _ = _design(te, pool_cols, scale_pool, mu, sd, extra)
        p = clf.predict_proba(Xte)[:, 1]
        base_rate = float(ytr.mean())
        prior = objs[(objs["era"] == "ai_race") & (pd.to_datetime(objs["day0"]) + pd.Timedelta(days=10) < qs)]
        cells = EO.cells(prior, cfg) if len(prior) else pd.DataFrame(columns=["pool", "tier", "era", "earns_odds", "p_up"])
        look = {(r.pool, r.tier): r.p_up for r in cells[(cells["era"] == "ai_race") & cells["earns_odds"]].itertuples()}
        pc = np.array([look.get(k, base_rate) if k is not None else base_rate for k in te["last_key"]])
        P.append(p); Pc.append(pc); Pb.append(np.full(len(te), base_rate)); Y.append((te["y"] > 0).astype(int).to_numpy())
        BL.append(te[blk_cols].sum(axis=1).to_numpy() > 0 if blk_cols else np.zeros(len(te), dtype=bool)); SZ.append(te["y"].to_numpy()); SZhat.append(reg_m.predict(Xte)); KEY.append(te[["ticker", "date"]])
        coef = clf.coef_[0]
        for t, g in te.groupby("ticker"):
            r = g.iloc[[-1]]
            x = _design(r, pool_cols, scale_pool, mu, sd, extra)[0][0]
            contrib = coef * x
            top = sorted(zip(cols, contrib), key=lambda z: -abs(z[1]))[:3]
            lat[t] = {"date": str(pd.Timestamp(r["date"].iloc[0]).date()), "p_up": round(float(clf.predict_proba(x[None, :])[0, 1]), 3),
                      "top_contributions": [{"feature": c, "log_odds": round(float(v), 3)} for c, v in top]}
    if not P:
        return {"rating": "red", "why": "no quarter had 200+ training rows", "n_train": 0, "n_test": int(len(test))}
    p, pc, pb, y = np.concatenate(P), np.concatenate(Pc), np.concatenate(Pb), np.concatenate(Y)
    sz, szh, key = np.concatenate(SZ), np.concatenate(SZhat), pd.concat(KEY, ignore_index=True)
    ll = {"model": _loss(p, y), "coin": _loss(np.full(len(y), 0.5), y), "base_rate": _loss(pb, y), "counted_odds": _loss(pc, y)}
    br = {"model": float(((p - y) ** 2).mean()), "coin": 0.25, "base_rate": float(((pb - y) ** 2).mean()), "counted_odds": float(((pc - y) ** 2).mean())}
    lo_b, hi_b = S["confident_band"]
    conf = (p < lo_b) | (p > hi_b)
    week = key["date"].dt.to_period("W").astype(str).to_numpy()
    uw = np.unique(week)
    wi = {w: np.where(week == w)[0] for w in uw}
    pcl = lambda q: np.clip(q, 1e-4, 1 - 1e-4)
    row_ll = lambda q: -(y * np.log(pcl(q)) + (1 - y) * np.log(1 - pcl(q)))
    L = {"model": row_ll(p), "coin": row_ll(np.full(len(y), 0.5)), "base_rate": row_ll(pb), "counted_odds": row_ll(pc)}
    hit = ((p > 0.5) == (y == 1)).astype(float)
    rng = np.random.default_rng(S["bootstrap_seed"])
    diffs, hr = [], []
    for _ in range(S["bootstrap_resamples"]):
        ix = np.concatenate([wi[w] for w in rng.choice(uw, size=len(uw), replace=True)])
        diffs.append((L["model"][ix] - L["counted_odds"][ix]).mean())
        c = conf[ix]
        if c.sum():
            hr.append(hit[ix][c].mean())
    d_lo, d_hi = (float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5)))
    n_conf = int(conf.sum())
    hits = int(hit[conf].sum())
    h_lo, h_hi = (float(np.percentile(hr, 2.5)), float(np.percentile(hr, 97.5))) if hr else (np.nan, np.nan)
    beats_all = ll["model"] < min(ll["coin"], ll["base_rate"], ll["counted_odds"])
    beats_two = ll["model"] < min(ll["coin"], ll["base_rate"])
    band_ok = n_conf >= S["min_confident_days"] and np.isfinite(h_lo) and (h_lo > 0.5 or h_hi < 0.5)
    if ll["model"] >= ll["coin"]:
        rating, why = "red", "does not beat a coin flip on the test days"
    elif beats_all and d_hi < 0 and band_ok:
        rating, why = "green", "beats coin, base rate and counted odds (weekly-bootstrap interval below 0) and the confident-day hit rate excludes 50%"
    else:
        rating = "yellow"
        why = ("beats coin and base rate" if beats_two else "beats the coin flip only") + ("" if beats_all else ", not the counted odds") + \
              ("" if d_hi < 0 or not beats_all else ", but not clearly beyond week-to-week noise") + ("; confident days thin or band includes 50%" if not band_ok else "")
    lo, hi = h_lo, h_hi
    inblk = np.concatenate(BL)
    def view(mask):
        m = np.asarray(mask)
        if int(m.sum()) < 20:
            return {"days": int(m.sum()), "note": "too few days"}
        ix0 = np.where(m)[0]
        wk = {w: ix0[week[ix0] == w] for w in np.unique(week[ix0])}
        ws = np.array(list(wk))
        rg = np.random.default_rng(S["bootstrap_seed"] + 1)
        dd = []
        for _ in range(S["bootstrap_resamples"]):
            ixx = np.concatenate([wk[w] for w in rg.choice(ws, size=len(ws), replace=True)])
            dd.append((L["model"][ixx] - L["counted_odds"][ixx]).mean())
        return {"days": int(m.sum()), "log_loss": {k: round(float(v[m].mean()), 4) for k, v in L.items()},
                "model_minus_counted_ci": [round(float(np.percentile(dd, 2.5)), 4), round(float(np.percentile(dd, 97.5)), 4)]}
    views = {"all_days": view(np.ones(len(y), dtype=bool)), "block_days": view(inblk), "excluding_block_days": view(~inblk)}
    mae = {"model": float(np.abs(sz - szh).mean()), "zero": float(np.abs(sz).mean())}
    return {"rating": rating, "why": why, "n_train": int(len(df[(df['date'] <= pd.Timestamp(S['train_end'])) & df['y'].notna()])), "n_test": int(len(y)),
            "tickers": int(df["ticker"].nunique()), "log_loss": {k: round(v, 4) for k, v in ll.items()}, "brier": {k: round(v, 4) for k, v in br.items()},
            "confident_days": n_conf, "confident_hit_rate": None if not n_conf else round(hits / n_conf, 3),
            "confident_band": None if not n_conf or not np.isfinite(lo) else [round(float(lo), 3), round(float(hi), 3)],
            "vs_counted_odds_ci": [round(d_lo, 4), round(d_hi, 4)], "trial": 4 if use_cells else (3 if talk else (2 if mood else 1)), "mood_coverage": {k: round(v, 3) for k, v in cover.items()}, "regime_views": views, "block_covariates_used": sorted(used_cov),
            "size_mae_x": {k: round(v, 3) for k, v in mae.items()}, "latest": lat}
