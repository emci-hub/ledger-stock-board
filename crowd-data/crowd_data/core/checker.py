"""Options checker: plain math on one contract's real quote (PROJECT_CONTEXT section 2, part 3).
Never estimates a price. Every input is a stored bid/ask; missing inputs give null outputs."""
from __future__ import annotations

import math


def _num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) else x


def check(contract: dict, underlying: float | None, cfg: dict) -> dict:
    L = cfg["labels"]
    fee = L["fee_per_contract"] / L["contract_multiplier"]
    bid, ask, strike = _num(contract.get("bid")), _num(contract.get("ask")), _num(contract.get("strike"))
    und, dte = _num(underlying), _num(contract.get("dte"))
    kind = contract.get("type")
    out = {"entry_per_share": None, "cost_per_contract": None, "max_loss": None, "breakeven_price": None,
           "move_needed_pct": None, "spread_pct": None, "intrinsic": None, "tax_per_share": None,
           "tax_pct_of_premium": None, "tax_per_day": None, "target_value": None, "stop_value": None}
    if ask is None or strike is None or kind not in ("C", "P"):
        return out
    entry = ask + fee
    out["entry_per_share"] = round(entry, 4)
    out["cost_per_contract"] = round(entry * L["contract_multiplier"], 2)
    out["max_loss"] = out["cost_per_contract"]          # buying options only: premium paid is the most you lose
    out["target_value"] = round(entry * L["target_multiple"], 4)
    out["stop_value"] = round(entry * L["stop_multiple"], 4)
    be = strike + entry if kind == "C" else strike - entry
    out["breakeven_price"] = round(be, 4)
    if bid is not None and ask > 0 and bid >= 0:
        mid = (bid + ask) / 2
        out["spread_pct"] = round((ask - bid) / mid * 100, 2) if mid > 0 else None
    if und is not None and und > 0:
        out["move_needed_pct"] = round((be / und - 1) * 100, 2)
        intrinsic = max(und - strike, 0.0) if kind == "C" else max(strike - und, 0.0)
        out["intrinsic"] = round(intrinsic, 4)
        tax = max(ask - intrinsic, 0.0)
        out["tax_per_share"] = round(tax, 4)
        out["tax_pct_of_premium"] = round(tax / ask * 100, 2) if ask > 0 else None
        out["tax_per_day"] = round(tax / dte, 4) if dte and dte > 0 else None
    return out


def trader(contract: dict, underlying: float | None, cfg: dict) -> dict | None:
    """Trader's view (dial signals.trader_ticket, default off; options-trader review rec 5). Plain math on the
    stored quote and its IV: delta, time decay and IV sensitivity in dollars per contract, the move the price
    implies by expiry, open interest / volume as stored, and a spread colour. Missing inputs give null outputs;
    nothing is estimated. Returns None while the dial is off."""
    T = (cfg.get("signals", {}).get("trader_ticket") or {})
    if not T.get("enabled"):
        return None
    from ..pricing import greeks
    L = cfg["labels"]
    mult = L["contract_multiplier"]
    bid, ask, strike = _num(contract.get("bid")), _num(contract.get("ask")), _num(contract.get("strike"))
    und, dte, iv = _num(underlying), _num(contract.get("dte")), _num(contract.get("iv"))
    kind = contract.get("type")
    out = {"delta": None, "theta_per_day": None, "vega_per_point": None, "expected_move": None,
           "expected_move_pct": None, "expected_low": None, "expected_high": None,
           "open_interest": _num(contract.get("open_interest")), "volume": _num(contract.get("volume")),
           "spread_badge": None}
    if bid is not None and ask is not None and ask > 0 and bid >= 0 and ask >= bid:
        sp = (ask - bid) / ((ask + bid) / 2) * 100 if ask + bid > 0 else None
        if sp is not None:
            out["spread_badge"] = next((b["name"] for b in T["spread_badges"] if sp <= b["max_pct"]),
                                       T["spread_badges"][-1]["name"])
    if None in (und, dte, iv, strike) or kind not in ("C", "P") or und <= 0 or dte <= 0 or iv <= 0:
        return out
    g = greeks(und, strike, dte / 365, iv, kind)
    out["delta"] = round(float(g["delta"]), 3)
    out["theta_per_day"] = round(float(g["theta_per_day"]) * mult, 2)
    out["vega_per_point"] = round(float(g["vega_per_point"]) * mult, 2)
    em = und * iv * math.sqrt(dte / 365)
    out["expected_move"] = round(em, 2)
    out["expected_move_pct"] = round(em / und * 100, 2)
    out["expected_low"], out["expected_high"] = round(und - em, 2), round(und + em, 2)
    return out
