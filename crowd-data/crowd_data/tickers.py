"""Build the ticker table from the watch list in config. US-listed names only; the rest are logged."""
from __future__ import annotations

import pandas as pd


def build_ticker_table(cfg: dict) -> tuple[pd.DataFrame, list[str]]:
    t = cfg["tickers"]
    rows: dict[str, dict] = {}

    def add(sym: str, group: str, layer: str | None = None) -> None:
        sym = sym.upper()
        row = rows.setdefault(sym, {"ticker": sym, "groups": [], "layers": []})
        if group not in row["groups"]:
            row["groups"].append(group)
        if layer and layer not in row["layers"]:
            row["layers"].append(layer)

    for sym in t.get("etf_base", []):
        add(sym, "etf_base")
    for layer, syms in (t.get("layers") or {}).items():
        for sym in syms:
            add(sym, "map", layer)
    for group in ("story", "rocket_watch", "context_ring"):
        for sym in t.get(group, []):
            add(sym, group)

    stars = {s.upper() for s in t.get("rocket_star", [])}
    caution = {s.upper() for s in t.get("permanent_caution", [])}
    table = pd.DataFrame(
        [
            {
                "ticker": r["ticker"],
                "groups": ",".join(r["groups"]),
                "layers": ",".join(r["layers"]),
                "rocket_star": r["ticker"] in stars,
                "permanent_caution": r["ticker"] in caution,
                "tradeable_product": any(g in ("etf_base", "map", "story", "rocket_watch") for g in r["groups"]),
            }
            for r in rows.values()
        ]
    ).sort_values("ticker").reset_index(drop=True)
    skipped = [f"{s}: not US-listed, skipped" for s in t.get("not_us_listed", [])]
    return table, skipped
