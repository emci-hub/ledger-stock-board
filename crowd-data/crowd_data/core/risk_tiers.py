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
from ..train_baseline import metrics, overlap_block_days


def settings(cfg: dict) -> dict:
    return cfg["signals"].get("tiers") or {"enabled": False, "levels": []}


def cutoffs(hist: pd.DataFrame, cfg: dict) -> list[float] | None:
    """Quantile mode: cut points (in %) of the chance of a double across past setups
    (strategy x bucket x direction with enough cases). None in fixed mode or with no usable setups."""
    S = settings(cfg)
    if S.get("split", "fixed") != "quantile" or hist is None or hist.empty:
        return None
    g = hist.groupby(["strategy", "bucket", "direction"])["outcome"]
    n, dbl = g.size(), g.apply(lambda o: float((o == "target").mean()) * 100)
    dbl = dbl[n >= cfg["signals"]["odds"]["min_cases"]]
    if dbl.empty:
        return None
    return [round(float(np.quantile(dbl, q)), 2) for q in S["quantiles"]]


def tier_for(o: dict, cfg: dict, cuts: list[float] | None = None) -> str | None:
    """o = a ticket's odds block. Quantile mode: placed by where its chance of a double falls among past
    setups (quantile_names, lowest chance first). Fixed mode: first level in `levels` it meets.
    An optional expected-profit floor applies to every tier; null = every bet counts (paper, to learn)."""
    S = settings(cfg)
    if not o or not o.get("enough") or o.get("double") is None:
        return None
    floor = S.get("min_expected_profit_pct")
    if floor is not None and (o.get("expected_profit_pct") is None or o["expected_profit_pct"] <= floor):
        return None
    if S.get("split", "fixed") == "quantile":
        if not cuts:
            return None
        names = S["quantile_names"]
        return names[sum(o["double"] >= c for c in cuts)]
    for lv in S["levels"]:
        lv_floor = lv.get("min_expected_profit_pct")
        if (o["double"] >= lv["min_double_chance"] and o["double"] < lv.get("max_double_chance", 101)
                and (lv_floor is None or (o.get("expected_profit_pct") or 0) > lv_floor)):
            return lv["name"]
    return None


def yolo_name(cfg: dict) -> str | None:
    """The YOLO tier: every CALL/PUT signal, no odds or profit filter. Doubles as the control group:
    a filtered tier is only worth having if it beats blind betting. None when signals.tiers.yolo is off."""
    S = settings(cfg)
    return S.get("yolo_name", "YOLO") if S.get("yolo") else None


def names(cfg: dict) -> list[str]:
    S = settings(cfg)
    base = list(reversed(S["quantile_names"])) if S.get("split", "fixed") == "quantile" else [lv["name"] for lv in S["levels"]]
    return base + ([yolo_name(cfg)] if yolo_name(cfg) else [])


def risk(returns: pd.Series) -> dict:
    """Plain risk numbers for a run of paper bets in date order, each bet the same size:
    longest losing streak, and the deepest drop of the running total (in % of one bet)."""
    r = returns.dropna().tolist()
    streak = worst = 0
    for x in r:
        streak = streak + 1 if x <= 0 else 0
        worst = max(worst, streak)
    total = peak = dd = 0.0
    for x in r:
        total += x
        peak = max(peak, total)
        dd = min(dd, total - peak)
    return {"worst_losing_streak": worst, "max_drawdown_pct": round(dd, 1) if r else None,
            "lose_all_pct": round(100 * float(np.mean([x <= -90 for x in r])), 1) if r else None}


def assign(tickets: list[dict], cfg: dict, hist: pd.DataFrame | None = None) -> list[float] | None:
    """Sets t['risk_tier'] on every CALL/PUT ticket (None = no tier). Does nothing when the dial is off.
    Returns the quantile cut points used (None in fixed mode)."""
    if not settings(cfg)["enabled"]:
        return None
    cuts = cutoffs(hist, cfg)
    yolo = yolo_name(cfg) is not None
    for t in tickets:
        bet = t.get("call") in ("CALL", "PUT") and not t.get("trial")      # trial setups are never anyone's bet
        t["risk_tier"] = tier_for(t.get("odds"), cfg, cuts) if bet else None
        if yolo:
            t["yolo"] = bet                 # every CALL/PUT is also a YOLO bet, whatever its tier
    return cuts


def backtest(labels: pd.DataFrame, data_tiers: pd.DataFrame, cfg: dict, prior_rows: int = 0) -> dict:
    """Same tiers on the test years: odds counted from training rows only, then each test row is placed
    in a tier and scored. Returns {bucket: {tier: metrics + t}} plus the luck bar.
    prior_rows = test rows already tried elsewhere (baseline results): tier rows re-slice the same signals,
    so the luck bar counts both instead of starting fresh."""
    from scipy.stats import norm
    S = settings(cfg)
    tier_of = dict(zip(data_tiers["ticker"], data_tiers["tier"]))
    lab = labels.assign(data_tier=labels["ticker"].map(tier_of))
    trial = set(cfg["strategies"].get("trial") or [])
    lab = lab[~lab["strategy"].isin(trial)]                      # trial setups never place a tier bet
    lab = lab[(lab["data_tier"] == "FULL") & (lab["outcome"] != "no_exit_data") & lab["return_pct"].notna()]
    train, test = time_split(lab, cfg)
    tier_names = names(cfg)
    test = test.sort_values("signal_date")
    cuts = cutoffs(train, cfg)
    placed = pd.Series([None] * len(test), index=test.index, dtype=object)
    for (s, b, d), idx in test.groupby(["strategy", "bucket", "direction"]).groups.items():
        placed.loc[idx] = tier_for(odds(train, s, b, d, cfg), cfg, cuts)
    out: dict = {"levels": tier_names, "cuts": cuts, "buckets": {}}
    bd = overlap_block_days(cfg)
    rows = 0
    for b in sorted(test["bucket"].unique()) if len(test) else []:
        out["buckets"][b] = {}
        for name in tier_names:
            pick = (test["bucket"] == b) & ((placed == name) if name != yolo_name(cfg) else True)
            r = test.loc[pick, "return_pct"]
            m = {**metrics(r, test.loc[pick, "signal_date"], bd), **risk(r)}
            m["t"] = round(float(m["expectancy_pct"] / (m["std_pct"] / np.sqrt(m["n"]))), 2) \
                if m["n"] > 1 and m["std_pct"] else None
            if bd:                  # dial data_check.strict.overlap: overlap-honest t replaces the plain one
                m["t_plain"], m["t"] = m["t"], m.get("t_block")
            out["buckets"][b][name] = m
            rows += m["n"] >= cfg["data_check"]["strict"]["min_test_trades"]
    alpha = S.get("luck_alpha", 0.05)
    m = max(int(rows) + int(prior_rows), 1)
    out["luck"] = {"rows": m, "tier_rows": int(rows), "prior_rows": int(prior_rows), "alpha": alpha,
                   "t_bar": round(float(norm.ppf(1 - alpha / (2 * m))), 2),
                   "min_trades": cfg["data_check"]["strict"]["min_test_trades"], "overlap_block_days": bd}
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
           "| bucket | tier | n | win rate | avg win | avg loss | per trade | t | worst losing streak | deepest drop | lost 90%+ | verdict |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for b, tiers in bt["buckets"].items():
        for name, m in tiers.items():
            f = lambda v, s="": "-" if v is None else f"{v}{s}"
            out.append(f"| {b} | {name} | {m['n']} | {f(m['win_rate'])} | {f(m['avg_win_pct'], '%')} | "
                       f"{f(m['avg_loss_pct'], '%')} | {f(m['expectancy_pct'], '%')} | {f(m['t'])} | {f(m.get('worst_losing_streak'))} | "
                       f"{f(m.get('max_drawdown_pct'), '%')} | {f(m.get('lose_all_pct'), '%')} | {m['verdict']} |")
    S = settings(cfg)
    if S.get("split", "fixed") == "quantile":
        cuts = bt.get("cuts")
        out += ["", f"Tiers split by the chance of a double among past setups (training years), quantiles {S['quantiles']}: "
                f"cut points {cuts if cuts else 'none (no setup had enough cases)'} %. "
                f"{', '.join(reversed(S['quantile_names']))} = highest chance first."]
    else:
        out += ["", "Levels (config signals.tiers.levels, first match wins):"]
        for lv in S["levels"]:
            out.append(f"- {lv['name']}: double chance {lv['min_double_chance']}%"
                       f"{' to ' + str(lv['max_double_chance']) + '%' if 'max_double_chance' in lv else '+'}")
    if yolo_name(cfg):
        out.append(f"{yolo_name(cfg)} = every signal, no filter (the control group). A tier that can't beat it isn't filtering anything. "
                   "Deepest drop = worst fall of the running total, in % of one bet (10 bets in a row at -100% = -1000%).")
    floor = S.get("min_expected_profit_pct")
    out.append(f"Expected-profit floor: {floor if floor is not None else 'none (every bet counts, to learn)'}. "
               f"Luck bar counts {L.get('prior_rows', 0)} baseline rows + {L.get('tier_rows', L['rows'])} tier rows.")
    return "\n".join(out) + "\n"
