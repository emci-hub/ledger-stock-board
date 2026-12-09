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
