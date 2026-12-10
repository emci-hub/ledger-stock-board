"""Premium-selling paper test (edge-reset chunk D, dial `premium_test`, default off). Report only, paper only.

Buying options pays the volatility risk premium (Bakshi & Kapadia 2003); this asks whether the other side, SELLING
defined-risk spreads, collects it on our data after real costs. Defined risk only: every short leg has a long leg
behind it, so the most a trade can lose is known at entry. Nothing here makes a ticket, a pick or a size, and
nothing holds stock (CLAUDE.md rule 8: no wheel, no bots). It is a backtest table.

Entries are unconditional (no signal): one per ticker per structure every `entry_every_days` chain days, and never
while the previous one is still open, so trades on one ticker never overlap. Costs follow the labels' rule: sell
legs at the BID, buy legs at the ASK, fee per leg each way; closing buys the short leg back at the ask and sells
the long leg at the bid. A leg without a real quote = no entry / no mark that day, never a guessed price.
Return is on risk: profit / (width - credit), so -100% = the full defined loss.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .clean_options import read_options
from .core.risk_tiers import risk
from .train_baseline import block_t

STRUCTURES = {"put_spread": ("P",), "call_spread": ("C",), "iron_condor": ("P", "C")}


def settings(cfg: dict) -> dict:
    return cfg.get("premium_test") or {}


def enabled(cfg: dict) -> bool:
    return bool(settings(cfg).get("enabled"))


def _legs(chain: pd.DataFrame, und: float, side: str, P: dict):
    """(short strike, long strike) for one vertical on this expiry chain. Short `short_otm_pct` out of the money,
    long `wing_width_pct` further out. Short needs a bid, long needs an ask. None if no such pair."""
    c = chain[(chain["type"] == side) & chain["bid"].notna() & chain["ask"].notna() & (chain["ask"] >= chain["bid"])]
    sgn = -1 if side == "P" else 1
    short_target = und * (1 + sgn * P["short_otm_pct"] / 100)
    shorts = c[(c["bid"] > 0) & (sgn * (c["strike"] - und) > 0)]
    if shorts.empty:
        return None
    ks = float(shorts.loc[(shorts["strike"] - short_target).abs().idxmin(), "strike"])
    longs = c[(c["ask"] > 0) & (sgn * (c["strike"] - ks) > 0)]
    if longs.empty:
        return None
    kl = float(longs.loc[(longs["strike"] - (ks + sgn * und * P["wing_width_pct"] / 100)).abs().idxmin(), "strike"])
    return ks, kl


def _pick_expiry(chain: pd.DataFrame, P: dict):
    c = chain[chain["dte"].between(P["min_dte"], P["max_dte"])]
    if c.empty:
        return None
    e = c.assign(_d=(c["dte"] - P["target_dte"]).abs()).sort_values("_d").iloc[0]
    return e["expiry"], float(e["dte"])


def open_trade(chain: pd.DataFrame, und: float, structure: str, cfg: dict):
    """Entry for one structure on one chain day, or None. Prices per share."""
    P, L = settings(cfg), cfg["labels"]
    fee = L["fee_per_contract"] / L["contract_multiplier"]
    if und is None or pd.isna(und):
        return None
    ex = _pick_expiry(chain, P)
    if ex is None:
        return None
    ch = chain[chain["expiry"] == ex[0]].drop_duplicates(["strike", "type"])
    q = ch.set_index(["strike", "type"])
    legs, credit, widths = [], 0.0, []
    for side in STRUCTURES[structure]:
        pair = _legs(ch, und, side, P)
        if pair is None:
            return None
        ks, kl = pair
        credit += float(q.loc[(ks, side), "bid"]) - float(q.loc[(kl, side), "ask"]) - 2 * fee
        widths.append(abs(ks - kl))
        legs.append((side, ks, kl))
    max_loss = max(widths) - credit
    if credit <= 0 or max_loss <= 0:
        return None
    return {"expiry": ex[0], "dte": ex[1], "legs": legs, "credit": credit, "max_loss": max_loss}


def day_quotes(day_chain: pd.DataFrame, expiry) -> pd.DataFrame:
    """One day's quotes for one expiry, one row per (strike, type). A day's chain holds every expiry (and a source
    may repeat a contract), so the trade's own expiry must be picked before looking up a strike."""
    return day_chain[day_chain["expiry"] == expiry].drop_duplicates(["strike", "type"]).set_index(["strike", "type"])


def close_cost(day_q: pd.DataFrame, legs: list, fee: float):
    """Cost to close every leg on one day (day_q from day_quotes): buy shorts back at the ask, sell longs at the
    bid. None if a quote is missing."""
    total = 0.0
    for side, ks, kl in legs:
        try:
            a, b = day_q.loc[(ks, side), "ask"], day_q.loc[(kl, side), "bid"]
        except KeyError:
            return None
        if pd.isna(a) or pd.isna(b):
            return None
        total += float(a) - float(b) + 2 * fee
    return total


def ticker_trades(ticker: str, stock: pd.DataFrame, options: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    P, L = settings(cfg), cfg["labels"]
    fee = L["fee_per_contract"] / L["contract_multiplier"]
    if options.empty or stock.empty:
        return pd.DataFrame()
    raw = stock.assign(date=pd.to_datetime(stock["date"])).set_index("date")["close"]
    by_day = dict(tuple(options.groupby("date")))
    days = sorted(by_day)
    rows = []
    for structure in P["structures"]:
        free_from, i = None, 0
        while i < len(days):
            d = days[i]
            if free_from is not None and d <= free_from:
                i += 1
                continue
            tr = open_trade(by_day[d], raw.get(d), structure, cfg)
            if tr is None:
                i += 1
                continue
            timeout = d + pd.Timedelta(days=int(tr["dte"] * P["timeout_fraction_of_dte"]))
            target = tr["credit"] * P["take_profit_pct"] / 100
            stop = -tr["credit"] * P["stop_loss_multiple"]
            out = {"outcome": "no_exit_data", "exit_date": pd.NaT, "pnl": np.nan}
            for x in days[i + 1:]:
                if x > timeout:
                    break
                cc = close_cost(day_quotes(by_day[x], tr["expiry"]), tr["legs"], fee)
                if cc is None:
                    continue
                pnl = tr["credit"] - cc
                out = {"outcome": "timeout", "exit_date": x, "pnl": pnl}
                if pnl >= target:
                    out["outcome"] = "target"
                    break
                if pnl <= stop:
                    out["outcome"] = "stop"
                    break
            rows.append({"ticker": ticker, "structure": structure, "entry_date": d, "expiry": tr["expiry"],
                         "legs": ";".join(f"{s}{ks:g}/{kl:g}" for s, ks, kl in tr["legs"]),
                         "credit": tr["credit"], "max_loss": tr["max_loss"], **out,
                         "return_on_risk_pct": out["pnl"] / tr["max_loss"] * 100 if pd.notna(out["pnl"]) else np.nan})
            end = out["exit_date"] if pd.notna(out["exit_date"]) else timeout
            free_from = end
            nxt = i + int(P["entry_every_days"])
            i = max(nxt, i + 1)
    return pd.DataFrame(rows)


def build_trades(cfg: dict, data_root, tickers: list[str], log=print) -> pd.DataFrame:
    from .progress import Progress
    store = data_root / "store"
    frames = []
    prog = Progress(len(tickers), "premium test", log)
    for t in tickers:
        sp = store / "stocks" / f"{t}.parquet"
        if not sp.exists():
            prog.done_one(f"{t}: no stock prices, skipped")
            continue
        df = ticker_trades(t, pd.read_parquet(sp), read_options(store, t, cfg), cfg)
        prog.done_one(f"{t}: {len(df)} paper spreads")
        if len(df):
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _row(g: pd.DataFrame, cfg: dict) -> dict:
    r = g.sort_values("entry_date")["return_on_risk_pct"]
    rr = r.dropna()
    tb, blocks = block_t(r, g.sort_values("entry_date")["entry_date"], cfg["data_check"]["strict"]["overlap"]["block_days"])
    return {"n": int(len(rr)), "win_rate": round(float((rr > 0).mean()), 3) if len(rr) else None,
            "avg_pct": round(float(rr.mean()), 2) if len(rr) else None, "t_block": tb, "n_blocks": blocks,
            **risk(rr)}


def summarize(trades: pd.DataFrame, cfg: dict, cheap_rich: pd.DataFrame | None = None) -> list[dict]:
    """Rows per structure x group (all / ETF / single names), plus x cheap/rich when vol-target predictions are
    given (columns ticker, date, pred_gap). Each row says whether it clears the pre-registered bar."""
    from .data_check import _bar
    if trades is None or trades.empty:
        return []
    etfs = set(cfg["tickers"].get("etf_base") or [])
    t = trades[trades["outcome"] != "no_exit_data"].copy()
    t["group"] = np.where(t["ticker"].isin(etfs), "ETF", "single names")
    if cheap_rich is not None and len(cheap_rich):
        cr = cheap_rich.assign(date=pd.to_datetime(cheap_rich["date"]))[["ticker", "date", "pred_gap"]]
        t = t.merge(cr.rename(columns={"date": "entry_date"}), on=["ticker", "entry_date"], how="left")
        t["vol_call"] = np.where(t["pred_gap"].isna(), None, np.where(t["pred_gap"] > 0, "cheap", "rich"))
    groups = [("all", t)] + [(g, d) for g, d in t.groupby("group")]
    rows = []
    for structure in settings(cfg)["structures"]:
        for gname, gd in groups:
            gs = gd[gd["structure"] == structure]
            if gs.empty:
                continue
            rows.append({"structure": structure, "group": gname, "vol_call": None, **_row(gs, cfg)})
            if "vol_call" in gs:
                for vc, gv in gs.dropna(subset=["vol_call"]).groupby("vol_call"):
                    rows.append({"structure": structure, "group": gname, "vol_call": vc, **_row(gv, cfg)})
    pre = cfg["data_check"].get("preregistered") or {}
    bar = _bar({"min_t": pre.get("min_t", 3.0), "alpha": pre.get("alpha", 0.05)}, max(len(rows), 1))
    for r in rows:
        r["bar"] = round(bar, 2)
        r["clears_bar"] = bool(r["t_block"] is not None and r["t_block"] >= bar and (r["avg_pct"] or 0) > 0)
    return rows


def to_markdown(rows: list[dict], trades: pd.DataFrame, cfg: dict) -> str:
    P = settings(cfg)
    n_all = 0 if trades is None else len(trades)
    lines = ["# Premium-selling paper test (defined risk, report only)", "",
             "Selling credit spreads instead of buying options. Paper and research only: no tickets, no sizing, "
             "no stock held (rule 8). Sell at the bid, buy at the ask, fees on every leg both ways.",
             f"Short leg {P['short_otm_pct']}% out of the money, wing {P['wing_width_pct']}% further; "
             f"{P['min_dte']}-{P['max_dte']} days to expiry; take profit at {P['take_profit_pct']}% of the credit, "
             f"stop at a loss of {P['stop_loss_multiple']}x the credit; one trade per ticker at a time.",
             "Return is on the money at risk: -100% = the full defined loss. t counts same-window trades as one bet. "
             "These win often and lose big now and then, so read the streak and the drop, not only the average.",
             f"Paper spreads opened: {n_all}.", ""]
    if not rows:
        lines.append("No closed paper spreads yet.")
        return "\n".join(lines) + "\n"
    lines += ["| structure | group | vol call | n | win rate | avg on risk | t (independent) | blocks | "
              "worst losing streak | deepest drop | lost 90%+ | clears bar |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda v, s="": "—" if v is None else f"{v}{s}"
    for r in rows:
        lines.append(f"| {r['structure']} | {r['group']} | {r['vol_call'] or 'all'} | {r['n']} | {f(r['win_rate'])} | "
                     f"{f(r['avg_pct'], '%')} | {f(r['t_block'])} | {r['n_blocks']} | {f(r['worst_losing_streak'])} | "
                     f"{f(r['max_drawdown_pct'], '%')} | {f(r['lose_all_pct'], '%')} | "
                     f"{'yes' if r['clears_bar'] else 'no'} (t >= {r['bar']}) |")
    return "\n".join(lines) + "\n"
