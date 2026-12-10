"""The daily signal run: health check -> strategies -> each specialist -> judge -> one document.

Runs on emci's PC after the day's data is in the store. Writes <data_root>/signals/runs/<date>.json.
Nothing here places a trade or talks to a broker. The document is what push_signals.py sends to the site.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..clean_options import read_options
from ..strategies import run_strategies
from .health import ticker_health
from .personality import personality
from .specialists import SPECIALISTS
from .ticket import now_iso, ticket_id, validate
from . import guard
from . import judge as judge_mod
from . import risk_tiers
from .readings import readings as setup_readings
from .odds import usable_history

RUN_SCHEMA = "crowd-signal-run/1"


def load_ticker(root: Path, ticker: str, as_of: pd.Timestamp, cfg: dict):
    store = root / "store"
    sp = store / "stocks" / f"{ticker}.parquet"
    stock = pd.read_parquet(sp) if sp.exists() else pd.DataFrame(columns=["date", "close", "adj_close"])
    stock = stock.assign(date=pd.to_datetime(stock["date"]))
    years = list(range(as_of.year - cfg["signals"]["options_years_back"], as_of.year + 1))
    opts = read_options(store, ticker, cfg, years)
    ep = store / "earnings" / f"{ticker}.parquet"
    earn = pd.read_parquet(ep) if ep.exists() else None
    return (stock[stock["date"] <= as_of].reset_index(drop=True),
            opts[pd.to_datetime(opts["date"]) <= as_of].reset_index(drop=True), earn)


def load_filings(root: Path, ticker: str, as_of: pd.Timestamp) -> pd.DataFrame | None:
    """SEC filing dates up to the run day (store/filings, from fetch_filings.py). None = never fetched."""
    p = root / "store" / "filings" / f"{ticker}.parquet"
    if not p.exists():
        return None
    f = pd.read_parquet(p)
    return f[pd.to_datetime(f["filed"]) <= as_of].reset_index(drop=True)


def usable_tickers(root: Path) -> pd.DataFrame:
    p = root / "store" / "tickers.parquet"
    if not p.exists():
        return pd.DataFrame(columns=["ticker", "tier"])
    t = pd.read_parquet(p)
    return t[t["tier"].isin(["FULL", "PARTIAL"])]


def recent_closes(stock: pd.DataFrame, as_of, cfg: dict) -> dict:
    """The stock's real daily closes up to the signal day, for the pick chart on /signals.
    Only stored closes; a missing close is left out, never filled."""
    n = int((cfg["signals"].get("chart") or {}).get("closes_days") or 0)
    if n <= 0 or stock is None or stock.empty:
        return {"closes": []}
    s = stock[pd.to_datetime(stock["date"]) <= pd.Timestamp(as_of)].dropna(subset=["close"]).tail(n)
    return {"closes": [{"date": str(pd.Timestamp(d).date()), "close": round(float(c), 4)}
                       for d, c in zip(s["date"], s["close"])]}


def ticker_tickets(ticker: str, tier: str | None, stock, opts, earn, as_of, cfg, specialists, origin,
                   filings=None) -> list[dict]:
    sig = run_strategies(stock, cfg, {"options": opts, "earnings": earn, "filings": filings})
    sig = sig[pd.to_datetime(sig["date"]) == as_of] if len(sig) else sig
    if sig.empty:
        return []
    S = cfg["signals"]
    chain = opts[pd.to_datetime(opts["date"]) == as_of]
    und_row = stock.loc[stock["date"] == as_of, "close"]
    und = float(und_row.iloc[0]) if len(und_row) else None
    pers = personality(stock, opts, as_of, cfg)
    chart = recent_closes(stock, as_of, cfg)
    trial = set(cfg["strategies"].get("trial") or [])
    out = []
    for _, s in sig.iterrows():
        for sp in specialists:
            fields = sp.ticket_fields(s.to_dict(), chain, und)
            if fields is None:
                continue
            t = {"schema": S["ticket_schema"], "desk": S["desk"], "origin": origin,
                 "id": ticket_id(as_of.date(), ticker, sp.name, s["strategy"], s["direction"], S["model_version"]),
                 "created_at": now_iso(), "signal_date": str(as_of.date()), "ticker": ticker, "tier": tier,
                 "strategy": s["strategy"], "direction": s["direction"], "specialist": sp.name,
                 "model_version": S["model_version"], "underlying_close": und, "personality": pers, "chart": chart,
                 "status": "open", "paper_only": True, "outcome": None,
                 "trial": s["strategy"] in trial, **fields}
            out.append(t)
    return out


def run_day(cfg: dict, root: Path, as_of, labels: pd.DataFrame | None = None, tickers: list[str] | None = None,
            origin: str = "paper", log=print, pause: dict | None = None) -> dict:
    as_of = pd.Timestamp(as_of)
    S = cfg["signals"]
    hist = usable_history(labels, as_of, cfg)
    specialists = [SPECIALISTS[n](cfg, hist) for n in S["specialists"]]
    tiers = usable_tickers(root)
    tier_of = dict(zip(tiers["ticker"], tiers["tier"]))
    names = tickers or list(tiers["ticker"])
    tickets, health, checked = [], {}, {}
    board_on = bool((S.get("ticker_board") or {}).get("enabled"))
    for tk in names:
        stock, opts, earn = load_ticker(root, tk, as_of, cfg)
        h = ticker_health(stock, opts, as_of, cfg)
        health[tk] = h
        if not h["ok"]:
            log(f"{tk}: data problem: {'; '.join(h['problems'])}")
            if board_on:
                checked[tk] = {"status": "data_problem", "problems": h["problems"], "setups": []}
            continue
        filings = load_filings(root, tk, as_of)
        ts = ticker_tickets(tk, tier_of.get(tk), stock, opts, earn, as_of, cfg, specialists, origin, filings)
        tickets += ts
        if ts:
            log(f"{tk}: {len(ts)} tickets")
        if board_on:
            ctx = {"options": opts, "earnings": earn, "filings": filings}
            checked[tk] = {"status": "signal" if ts else "sat_out",
                           "setups": setup_readings(stock, ctx, as_of, cfg, {t["strategy"] for t in ts})}
    judge_mod.judge(tickets, cfg)
    tier_cuts = risk_tiers.assign(tickets, cfg, hist)
    if pause is None:
        pause = guard.pause_state(load_ledger(root), cfg, guard.resume_after(root))
    guard.apply_pause(tickets, pause)
    if pause["paused"]:
        log("AUTO-PAUSED: " + "; ".join(pause["reasons"]))
    for t in tickets:                       # the stock list shows which one the judge picked
        if t["ticker"] in checked and t["judge"]["picked"]:
            checked[t["ticker"]]["picked"] = {"call": t["call"], "strategy": t["strategy"], "specialist": t["specialist"],
                                              "id": t["id"]}
    for t in tickets:
        errs = validate(t)
        if errs:
            raise ValueError(f"bad ticket {t['id']}: {errs}")
    bad = sorted(k for k, v in health.items() if not v["ok"])
    return {"schema": RUN_SCHEMA, "desk": S["desk"], "as_of": str(as_of.date()), "created_at": now_iso(),
            "model_version": S["model_version"], "origin": origin, "paper_only": True,
            "strategies": cfg["strategies"]["enabled"], "specialists": S["specialists"],
            "risk_tiers": risk_tiers.names(cfg) if risk_tiers.settings(cfg)["enabled"] else None,
            "risk_tier_cuts": tier_cuts,
            "history_cases": int(len(hist)),
            "health": {"ok": not bad, "tickers_checked": len(health), "data_problems": {k: health[k]["problems"] for k in bad},
                       "pause": {k: pause[k] for k in ("paused", "reasons", "losing_streak", "resume_after")},
                       **({"checked": checked} if board_on else {})},
            "tickets": tickets, "updates": []}


def save_run(doc: dict, root: Path) -> Path:
    from .ticket import dumps
    d = root / "signals" / "runs"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{doc['as_of']}.json"
    p.write_text(dumps(doc), encoding="utf-8")
    return p


def load_ledger(root: Path) -> dict[str, dict]:
    """Every ticket ever written on this PC, with later closes/notes applied. Keyed by ticket id."""
    tickets: dict[str, dict] = {}
    for kind in ("runs", "updates"):
        d = root / "signals" / kind
        for p in sorted(d.glob("*.json")) if d.exists() else []:
            doc = json.loads(p.read_text(encoding="utf-8"))
            for t in doc.get("tickets", []):
                tickets.setdefault(t["id"], t)            # first write wins: never edited
            for u in doc.get("updates", []):
                if u["id"] in tickets:
                    tickets[u["id"]] = {**tickets[u["id"]], **{k: u[k] for k in ("status", "outcome", "closed_at", "note") if k in u}}
    return tickets
