"""High / Medium / Low risk paper tiers (dial signals.tiers.enabled, default off).

Paper only, forever. A tier is a label on a CALL/PUT ticket, made from its counted odds:
the chance of a double and the expected profit after costs. Levels are checked in config order and
the first match wins. Every ticket that lands in a tier counts as that tier's paper bet, whether or not
the judge picked it as the one headline pick for its ticker, so each tier builds its own record.

What this adds: a separate live record per risk level and an earlier read on which level pays.
What it does not add: new information. History already "bets" every signal (backtest below), and
three slices per specialist means three more chances to be fooled by luck, so each tier row gets
the same luck bar as the data check.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .odds import odds
from ..split import time_split
from ..train_baseline import metrics


def settings(cfg: dict) -> dict:
    return cfg["signals"].get("tiers") or {"enabled": False, "levels": []}


def tier_for(o: dict, cfg: dict) -> str | None:
    """o = a ticket's odds block. Returns the first level it meets, or None."""
    if not o or not o.get("enough") or o.get("expected_profit_pct") is None or o.get("double") is None:
        return None
    for lv in settings(cfg)["levels"]:
        if (o["double"] >= lv["min_double_chance"] and o["double"] < lv.get("max_double_chance", 101)
                and o["expected_profit_pct"] > lv["min_expected_profit_pct"]):
            return lv["name"]
    return None


def assign(tickets: list[dict], cfg: dict) -> list[dict]:
    """Sets t['risk_tier'] on every CALL/PUT ticket (None = no tier). Does nothing when the dial is off."""
    if not settings(cfg)["enabled"]:
        return tickets
    for t in tickets:
        t["risk_tier"] = tier_for(t.get("odds"), cfg) if t.get("call") in ("CALL", "PUT") else None
    return tickets


def backtest(labels: pd.DataFrame, data_tiers: pd.DataFrame, cfg: dict) -> dict:
    """Same tiers on the test years: odds counted from training rows only, then each test row is placed
    in a tier and scored. Returns {bucket: {tier: metrics + t}} plus the luck bar."""
    from scipy.stats import norm
    S = settings(cfg)
    tier_of = dict(zip(data_tiers["ticker"], data_tiers["tier"]))
    lab = labels.assign(data_tier=labels["ticker"].map(tier_of))
    lab = lab[(lab["data_tier"] == "FULL") & (lab["outcome"] != "no_exit_data") & lab["return_pct"].notna()]
    train, test = time_split(lab, cfg)
    names = [lv["name"] for lv in S["levels"]]
    placed = pd.Series([None] * len(test), index=test.index, dtype=object)
    for (s, b, d), idx in test.groupby(["strategy", "bucket", "direction"]).groups.items():
        placed.loc[idx] = tier_for(odds(train, s, b, d, cfg), cfg)
    out: dict = {"levels": names, "buckets": {}}
    rows = 0
    for b in sorted(test["bucket"].unique()) if len(test) else []:
        out["buckets"][b] = {}
        for name in names:
            r = test.loc[(test["bucket"] == b) & (placed == name), "return_pct"]
            m = metrics(r)
            m["t"] = round(float(m["expectancy_pct"] / (m["std_pct"] / np.sqrt(m["n"]))), 2) \
                if m["n"] > 1 and m["std_pct"] else None
            out["buckets"][b][name] = m
            rows += m["n"] >= cfg["data_check"]["strict"]["min_test_trades"]
    alpha = S.get("luck_alpha", 0.05)
    out["luck"] = {"rows": int(max(rows, 1)), "alpha": alpha,
                   "t_bar": round(float(norm.ppf(1 - alpha / (2 * max(rows, 1)))), 2),
                   "min_trades": cfg["data_check"]["strict"]["min_test_trades"]}
    for tiers in out["buckets"].values():
        for m in tiers.values():
            m["verdict"] = verdict(m, out["luck"])
    return out


def verdict(m: dict, luck: dict) -> str:
    if m["n"] < luck["min_trades"]:
        return "still learning"
    if m["expectancy_pct"] is None or m["expectancy_pct"] <= 0:
        return "not paying"
    return "passes luck check" if (m["t"] or 0) >= luck["t_bar"] else "positive, could be luck"


def to_markdown(bt: dict, cfg: dict) -> str:
    L = bt["luck"]
    out = ["# Risk tier backtest (paper only)", "",
           "Odds counted from training years only; each test-year signal placed in its tier. "
           "Every signal is a bet here, so this is the same record live paper tiers will build, just older.", "",
           f"Luck bar: {L['rows']} tier rows with {L['min_trades']}+ trades, so a tier needs t >= {L['t_bar']} "
           f"(alpha {L['alpha']}). More tiers = a higher bar.", "",
           "| bucket | tier | n | win rate | avg win | avg loss | per trade | t | verdict |", "|---|---|---|---|---|---|---|---|---|"]
    for b, tiers in bt["buckets"].items():
        for name, m in tiers.items():
            f = lambda v, s="": "-" if v is None else f"{v}{s}"
            out.append(f"| {b} | {name} | {m['n']} | {f(m['win_rate'])} | {f(m['avg_win_pct'], '%')} | "
                       f"{f(m['avg_loss_pct'], '%')} | {f(m['expectancy_pct'], '%')} | {f(m['t'])} | {m['verdict']} |")
    out += ["", "Levels (config signals.tiers.levels, first match wins):"]
    for lv in settings(cfg)["levels"]:
        out.append(f"- {lv['name']}: double chance {lv['min_double_chance']}%"
                   f"{' to ' + str(lv['max_double_chance']) + '%' if 'max_double_chance' in lv else '+'}, "
                   f"expected profit above {lv['min_expected_profit_pct']}%")
    return "\n".join(out) + "\n"
