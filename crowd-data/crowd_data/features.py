"""Features known at the close of the signal date. Past and same-day data only (look-ahead test checks it)."""
from __future__ import annotations

import numpy as np
import pandas as pd

STOCK_FEATURES = ["ret_5", "ret_20", "vol_ratio_20", "dist_20d_high", "realized_vol_20"]
OPTION_FEATURES = ["iv_atm", "oi_atm"]


def stock_features(stock: pd.DataFrame) -> pd.DataFrame:
    s = stock.sort_values("date").reset_index(drop=True)
    c, v = s["adj_close"], s["adj_volume"]
    f = pd.DataFrame({"date": pd.to_datetime(s["date"])})
    f["ret_5"] = c / c.shift(5) - 1
    f["ret_20"] = c / c.shift(20) - 1
    f["vol_ratio_20"] = v / v.shift(1).rolling(20).mean()
    f["dist_20d_high"] = c / s["adj_high"].rolling(20).max() - 1
    f["realized_vol_20"] = np.log(c / c.shift(1)).rolling(20).std() * np.sqrt(252)
    return f


def option_features(chain_on_day: pd.DataFrame, underlying: float | None, direction: str,
                    use_oi: bool) -> dict:
    """IV (and open interest where real) of the contract nearest the money on the signal day."""
    if chain_on_day is None or chain_on_day.empty or underlying is None or pd.isna(underlying):
        return {"iv_atm": np.nan, "oi_atm": np.nan}
    c = chain_on_day[chain_on_day["type"] == direction]
    if c.empty:
        return {"iv_atm": np.nan, "oi_atm": np.nan}
    row = c.loc[(c["strike"] - underlying).abs().idxmin()]
    return {"iv_atm": row["iv"], "oi_atm": row["open_interest"] if use_oi else np.nan}


# ---- Volatility feature set (dial features.vol_set, default off) ----
# The option predictors the literature uses: implied vs realized vol (Goyal & Saretto 2009), IV percentile,
# term-structure slope (Vasquez 2017), put skew (Xing, Zhang & Zhao 2010), and the earnings calendar.
# Every value is read from the signal day's own chain or earlier days; a missing input stays NaN.
VOL_FEATURES = ["iv_rv_gap", "iv_pct", "term_slope", "skew", "days_to_earnings", "earnings_in_life"]


def vol_settings(cfg: dict) -> dict:
    return (cfg.get("features") or {}).get("vol_set") or {}


def vol_enabled(cfg: dict) -> bool:
    return bool(vol_settings(cfg).get("enabled"))


def feature_list(cfg: dict) -> list[str]:
    """Model inputs: the base set, plus the volatility set when its dial is on."""
    return STOCK_FEATURES + OPTION_FEATURES + (VOL_FEATURES if vol_enabled(cfg) else [])


def _atm(chain: pd.DataFrame | None, und, types: tuple, target_dte: float):
    """(IV, dte) at the money for the expiry nearest target_dte: average over the given types. NaN if none."""
    if chain is None or chain.empty or und is None or pd.isna(und):
        return np.nan, np.nan
    c = chain[chain["type"].isin(types) & chain["iv"].notna() & (chain["iv"] > 0) & chain["dte"].notna()]
    if c.empty:
        return np.nan, np.nan
    gap = (c["dte"].astype("float64") - target_dte).abs()
    c = c[gap == gap.min()]
    ivs = [float(g.loc[(g["strike"] - und).abs().idxmin(), "iv"]) for _, g in c.groupby("type")]
    return float(np.mean(ivs)), float(c["dte"].iloc[0])


def atm_iv_series(by_day: dict, und_of, target_dte: float) -> pd.Series:
    """30-day-style ATM IV (calls and puts averaged) for every day with a chain. und_of(date) -> stock price."""
    out = {d: _atm(ch, und_of(d), ("C", "P"), target_dte)[0] for d, ch in by_day.items()}
    return pd.Series(out, dtype="float64").sort_index()


def iv_percentile(series: pd.Series, day, window: int, min_days: int) -> float:
    """Share (%) of the past `window` days whose ATM IV was below today's. Today and earlier only."""
    if series.empty:
        return np.nan
    past = series[series.index <= day].dropna().iloc[-window:]
    if len(past) < min_days or day not in past.index:
        return np.nan
    return float((past.iloc[:-1] < past.iloc[-1]).mean() * 100)


def vol_features(chain: pd.DataFrame | None, und, day, iv_series: pd.Series, realized_vol: float,
                 earnings: pd.DataFrame | None, cfg: dict) -> dict:
    """Signal-day volatility features. earnings_in_life is filled per contract by earnings_in_life()."""
    v = vol_settings(cfg)
    iv_now = iv_series.get(day, np.nan) if len(iv_series) else np.nan
    near, near_dte = _atm(chain, und, ("C", "P"), v["near_dte"])
    far, far_dte = _atm(chain, und, ("C", "P"), v["far_dte"])
    slope = far - near if pd.notna(near_dte) and pd.notna(far_dte) and far_dte > near_dte else np.nan
    skew = np.nan
    put_atm, put_dte = _atm(chain, und, ("P",), v["target_dte"])
    if pd.notna(put_atm):
        p = chain[(chain["type"] == "P") & (chain["dte"].astype("float64") == put_dte) & chain["iv"].notna()
                  & (chain["iv"] > 0)]
        target_k = und * (1 - v["skew_otm_pct"] / 100)
        row = p.loc[(p["strike"] - target_k).abs().idxmin()]
        atm_k = p.loc[(p["strike"] - und).abs().idxmin(), "strike"]
        skew = float(row["iv"]) - put_atm if row["strike"] != atm_k else np.nan
    nxt = next_earnings(earnings, day)
    return {"iv_rv_gap": iv_now - realized_vol if pd.notna(iv_now) and pd.notna(realized_vol) else np.nan,
            "iv_pct": iv_percentile(iv_series, day, v["rank_days"], v["rank_min_days"]),
            "term_slope": slope, "skew": skew,
            "days_to_earnings": float((nxt - pd.Timestamp(day)).days) if nxt is not None else np.nan}


def next_earnings(earnings: pd.DataFrame | None, day):
    """First report date strictly after the signal day; None when there is no earnings data."""
    if earnings is None or not len(earnings) or "report_date" not in earnings:
        return None
    d = pd.to_datetime(earnings["report_date"])
    later = d[d > pd.Timestamp(day)]
    return later.min() if len(later) else None


def earnings_in_life(earnings: pd.DataFrame | None, day, expiry) -> float:
    """1 if the next report lands on or before the contract's expiry, 0 if not, NaN when no later date is known."""
    nxt = next_earnings(earnings, day)
    return np.nan if nxt is None else float(nxt <= pd.Timestamp(expiry))
