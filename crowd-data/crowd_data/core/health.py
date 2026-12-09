"""Data health check before every signal run (PROJECT_CONTEXT 8b, item 2). Missing or stale data means
no signals for that ticker, recorded as "data problem", never a silent guess."""
from __future__ import annotations

import pandas as pd


def ticker_health(stock: pd.DataFrame, options: pd.DataFrame, as_of, cfg: dict) -> dict:
    as_of = pd.Timestamp(as_of)
    allow = pd.Timedelta(days=cfg["signals"]["health"]["max_stale_days"])
    problems = []
    last_stock = pd.to_datetime(stock["date"]).max() if len(stock) else None
    if last_stock is None or last_stock < as_of - allow:
        problems.append(f"no stock price for {as_of.date()} (last {None if last_stock is None else last_stock.date()})")
    elif stock.loc[pd.to_datetime(stock["date"]) == last_stock, "adj_close"].isna().any():
        problems.append("stock close missing")
    last_opt = pd.to_datetime(options["date"]).max() if len(options) else None
    if last_opt is None or last_opt < as_of - allow:
        problems.append(f"no option quotes for {as_of.date()} (last {None if last_opt is None else last_opt.date()})")
    else:
        today = options[pd.to_datetime(options["date"]) == last_opt]
        if not ((today["bid"] > 0) & (today["ask"] > today["bid"])).any():
            problems.append("no valid two-sided option quotes")
    return {"ok": not problems, "problems": problems}
