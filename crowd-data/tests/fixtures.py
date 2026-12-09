"""Tiny synthetic raw files shaped like philippdubach / lambdaclass. Built in a temp folder; never committed."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def raw_options(symbol="nvda") -> pd.DataFrame:
    rows = []
    for date in ["2016-12-30", "2024-06-07", "2024-06-10", "2025-01-02"]:
        for strike, typ, bid, ask in [(120.0, "call", 2.0, 2.2), (120.0, "put", 0.0, 0.0), (125.0, "call", 3.0, 2.5)]:
            rows.append({"contract_id": f"{symbol}{date}{strike}{typ}", "symbol": symbol.upper(),
                         "expiration": "2025-06-20", "strike": strike, "type": typ, "last": 1.0,
                         "mark": (bid + ask) / 2, "bid": bid, "bid_size": 1, "ask": ask, "ask_size": 1,
                         "volume": 10, "open_interest": 100, "date": date, "implied_volatility": 0.5,
                         "delta": 0.4, "gamma": 0.1, "theta": -0.1, "vega": 0.2, "rho": 0.01,
                         "in_the_money": False})
    return pd.DataFrame(rows)


def raw_underlying(symbol="nvda") -> pd.DataFrame:
    return pd.DataFrame({"symbol": symbol.upper(), "date": ["2024-06-07", "2024-06-10", "2025-01-02"],
                         "open": [1.0] * 3, "high": [1.0] * 3, "low": [1.0] * 3,
                         "close": [1208.88, 121.79, 138.31], "adjusted_close": [120.88, 121.79, 138.31],
                         "volume": [1] * 3, "dividend_amount": [0.0] * 3, "split_coefficient": [1.0, 10.0, 1.0]})


def parquet_bytes(df: pd.DataFrame, tmp: Path, name: str) -> bytes:
    p = tmp / name
    df.to_parquet(p, index=False)
    return p.read_bytes()


class FakeWeb:
    """url -> bytes. Records every request so tests can count them."""

    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.calls: list[str] = []

    def __call__(self, url: str):
        self.calls.append(url)
        if url not in self.files:
            raise IOError(f"404 {url}")
        data = self.files[url]
        yield data[: len(data) // 2]
        yield data[len(data) // 2:]


def release_json(assets: dict[str, str]) -> bytes:
    return json.dumps({"assets": [{"name": n, "browser_download_url": u, "size": 1} for n, u in assets.items()]}).encode()


def all_strategies_cfg():
    """Config with retired strategies put back: tests pin their own setup list, not the current retirements."""
    import yaml
    from crowd_data.config import PKG_ROOT, load_config
    cfg = load_config()
    raw = yaml.safe_load((PKG_ROOT / "config.yaml").read_text(encoding="utf-8"))
    cfg["strategies"]["enabled"] = list(raw["strategies"]["enabled"])
    cfg["strategies"]["retired"] = []
    return cfg
