"""Timing chooser (edge-reset chunk E, dial `timing_chooser`, default off). Paper backtest only.

emci (2026-12-10): "know when to straddle or when's best time to call and put ... only when the gauge says
options are cheap and worth it." The cheap/rich gauge is the vol target's out-of-sample prediction
(crowd_data/vol_target.py). Each ticker-day gets one action:

  cheap + a rule signal that day -> CALL or PUT (the signal's direction, its labelled return)
  cheap + no signal              -> LONG STRADDLE (call + put, wins on a big move either way)
  rich                           -> SELL a defined-risk spread (the premium test's trade opened that day)
  otherwise                      -> SIT OUT

Every action is compared with its every-day baseline (every straddle, every signal, every spread), with the
overlap t and the pre-registered bar. All returns are % of the money at risk on that bet. Nothing here makes a
ticket or a pick: the scoreboard gets a `timing_chooser` block whose plain words a pick card may show only for
an action that clears the bar (`cleared`).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .train_baseline import block_t

PLAIN = {"call_put": "Options look cheap and a setup points one way: buy the call or put it points to.",
         "straddle": "Options look cheap and nothing points one way: a straddle (call + put) gains on a big move either way.",
         "sell_spread": "Options look expensive: selling a defined-risk spread collects the extra.",
         "chooser": "Follow the gauge: cheap means buy (straddle, or call/put with a setup), expensive means sell a spread, "
                    "anything else means sit out."}


def settings(cfg: dict) -> dict:
    return cfg.get("timing_chooser") or {}


def enabled(cfg: dict) -> bool:
    return bool(settings(cfg).get("enabled"))


def choose(pred: pd.DataFrame, labels: pd.DataFrame | None, spreads: pd.DataFrame | None, cfg: dict) -> pd.DataFrame:
    """One row per ticker-day the gauge covers: action + that bet's return (% of money at risk; NaN = no trade
    data). pred: vol_target.predictions at one horizon (ticker, date, pred_gap, straddle_ret)."""
    T = settings(cfg)
    if pred is None or pred.empty:
        return pd.DataFrame(columns=["ticker", "date", "pred_gap", "action", "return_pct"])
    p = pred[["ticker", "date", "pred_gap", "straddle_ret"]].copy()
    p["date"] = pd.to_datetime(p["date"])
    if labels is not None and len(labels):
        lab = labels[(labels["bucket"] == T["signal_bucket"]) & labels["return_pct"].notna()]
        lab = (lab.assign(date=pd.to_datetime(lab["signal_date"])).sort_values("strategy")
               .drop_duplicates(["ticker", "date"])[["ticker", "date", "direction", "return_pct"]])
        p = p.merge(lab.rename(columns={"return_pct": "signal_ret"}), on=["ticker", "date"], how="left")
    else:
        p["direction"], p["signal_ret"] = np.nan, np.nan
    if spreads is not None and len(spreads):
        sp = spreads[(spreads["structure"] == T["rich_structure"]) & (spreads["outcome"] != "no_exit_data")]
        sp = sp.assign(date=pd.to_datetime(sp["entry_date"]))[["ticker", "date", "return_on_risk_pct"]]
        p = p.merge(sp.rename(columns={"return_on_risk_pct": "spread_ret"}), on=["ticker", "date"], how="left")
    else:
        p["spread_ret"] = np.nan
    cheap, rich = p["pred_gap"] > T["cheap_min_gap"], p["pred_gap"] < T["rich_max_gap"]
    has_sig = p["direction"].notna()
    p["action"] = np.select([cheap & has_sig, cheap & ~has_sig, rich], ["call_put", "straddle", "sell_spread"],
                            "sit_out")
    p["return_pct"] = np.select([p["action"] == "call_put", p["action"] == "straddle", p["action"] == "sell_spread"],
                                [p["signal_ret"], p["straddle_ret"], p["spread_ret"]], np.nan)
    return p


def _stats(r: pd.Series, dates: pd.Series, cfg: dict) -> dict:
    r = r.dropna()
    if r.empty:
        return {"n": 0, "avg_pct": None, "win_rate": None, "t_block": None, "n_blocks": 0}
    t, blocks = block_t(r, pd.to_datetime(dates.loc[r.index]), cfg["data_check"]["strict"]["overlap"]["block_days"])
    return {"n": int(len(r)), "avg_pct": round(float(r.mean()), 2), "win_rate": round(float((r > 0).mean()), 3),
            "t_block": t, "n_blocks": blocks}


def backtest(chosen: pd.DataFrame, cfg: dict) -> dict:
    """Rows: each action and the whole chooser, beside the every-day baseline for the same kind of bet."""
    from .data_check import _bar
    if chosen is None or chosen.empty:
        return {"rows": [], "sit_out_pct": None, "bar": None, "cleared": []}
    base = {"call_put": chosen["signal_ret"], "straddle": chosen["straddle_ret"], "sell_spread": chosen["spread_ret"]}
    rows = []
    for act in ("call_put", "straddle", "sell_spread"):
        m = chosen["action"] == act
        rows.append({"action": act, "plain": PLAIN[act], "chooser": _stats(chosen.loc[m, "return_pct"], chosen["date"], cfg),
                     "every_day": _stats(base[act], chosen["date"], cfg)})
    taken = chosen[chosen["action"] != "sit_out"]
    every = pd.concat([base["call_put"], base["straddle"], base["sell_spread"]])
    rows.append({"action": "chooser", "plain": PLAIN["chooser"], "chooser": _stats(taken["return_pct"], chosen["date"], cfg),
                 "every_day": _stats(every.reset_index(drop=True),
                                     pd.concat([chosen["date"]] * 3).reset_index(drop=True), cfg)})
    pre = cfg["data_check"].get("preregistered") or {}
    bar = round(_bar({"min_t": pre.get("min_t", 3.0), "alpha": pre.get("alpha", 0.05)}, 2 * len(rows)), 2)
    for r in rows:
        c, e = r["chooser"], r["every_day"]
        r["clears_bar"] = bool(c["t_block"] is not None and c["t_block"] >= bar and (c["avg_pct"] or 0) > 0)
        r["beats_every_day"] = bool(c["avg_pct"] is not None and e["avg_pct"] is not None and c["avg_pct"] > e["avg_pct"])
    return {"rows": rows, "bar": bar, "sit_out_pct": round(100 * float((chosen["action"] == "sit_out").mean()), 1),
            "cleared": [r["action"] for r in rows if r["clears_bar"] and r["beats_every_day"]]}


def block(bt: dict) -> dict | None:
    """Scoreboard block. A pick card may print an action's plain words only when it is in `cleared`."""
    if not bt.get("rows"):
        return None
    return {"paper_only": True, "bar": bt["bar"], "cleared": bt["cleared"],
            "actions": [{"action": r["action"], "plain": r["plain"], "n": r["chooser"]["n"],
                         "avg_pct": r["chooser"]["avg_pct"], "t": r["chooser"]["t_block"],
                         "every_day_avg_pct": r["every_day"]["avg_pct"], "clears_bar": r["clears_bar"]}
                        for r in bt["rows"]]}


def to_markdown(bt: dict, cfg: dict, notes: list[str] | None = None) -> str:
    T = settings(cfg)
    lines = ["# Timing chooser (paper only)", "",
             "The cheap/rich gauge picks what to play each ticker-day: cheap + a setup = call or put; cheap + no "
             "setup = long straddle; expensive = sell a defined-risk spread; anything else = sit out. Each is "
             "compared with doing the same bet every day. Returns are % of the money at risk.",
             f"Cheap = predicted gap above {T['cheap_min_gap']}; expensive = below {T['rich_max_gap']}. "
             f"Signals from bucket {T['signal_bucket']}; spread = {T['rich_structure']}.", ""]
    lines += [f"- {n}" for n in (notes or [])]
    if not bt["rows"]:
        lines.append("No ticker-days with a gauge reading yet (turn vol_target on).")
        return "\n".join(lines) + "\n"
    lines += [f"Sat out on {bt['sit_out_pct']}% of ticker-days. Bar: t >= {bt['bar']} on independent bets.", "",
              "| play | when the gauge says | n | avg % | win rate | t | every day: n | every day: avg % | clears bar | beats every day |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    f = lambda v: "—" if v is None else v
    for r in bt["rows"]:
        c, e = r["chooser"], r["every_day"]
        lines.append(f"| {r['action']} | {r['plain']} | {c['n']} | {f(c['avg_pct'])} | {f(c['win_rate'])} | "
                     f"{f(c['t_block'])} | {e['n']} | {f(e['avg_pct'])} | {'yes' if r['clears_bar'] else 'no'} | "
                     f"{'yes' if r['beats_every_day'] else 'no'} |")
    lines += ["", "Cleared (may show on a pick card): " + (", ".join(bt["cleared"]) or "none yet.")]
    return "\n".join(lines) + "\n"
