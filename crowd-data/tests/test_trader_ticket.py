"""Trader's view on each pick (dial signals.trader_ticket, default off; review rec 5)."""
import copy

import pytest

from crowd_data.config import load_config
from crowd_data.core import checker, engine
from crowd_data.pricing import greeks

from test_core import _test_strategies, build_store, history, make_cfg  # noqa: F401 (fixture)

CFG = load_config()


def on(cfg=CFG):
    c = copy.deepcopy(cfg)
    c["signals"]["trader_ticket"]["enabled"] = True
    return c


K = {"strike": 100.0, "type": "C", "dte": 30, "bid": 3.9, "ask": 4.1, "iv": 0.3, "open_interest": 1500.0,
     "volume": 200.0}


def test_dial_ships_off_and_returns_nothing():
    assert CFG["signals"]["trader_ticket"]["enabled"] is False
    assert checker.trader(K, 100.0, CFG) is None


def test_trader_math_in_dollars_per_contract():
    cfg = on()
    v = checker.trader(K, 100.0, cfg)
    g = greeks(100.0, 100.0, 30 / 365, 0.3, "C")
    mult = cfg["labels"]["contract_multiplier"]
    assert v["delta"] == pytest.approx(float(g["delta"]), abs=1e-3)
    assert v["theta_per_day"] == pytest.approx(float(g["theta_per_day"]) * mult, abs=0.01) and v["theta_per_day"] < 0
    assert v["expected_move"] == pytest.approx(100 * 0.3 * (30 / 365) ** 0.5, abs=0.01)
    assert v["expected_low"] < 100 < v["expected_high"]
    assert v["open_interest"] == 1500.0 and v["volume"] == 200.0
    put = checker.trader({**K, "type": "P"}, 100.0, cfg)
    assert put["delta"] < 0


def test_spread_badge_uses_config_cuts():
    cfg = on()
    badges = cfg["signals"]["trader_ticket"]["spread_badges"]
    assert checker.trader(K, 100.0, cfg)["spread_badge"] == badges[0]["name"]          # 5% gap
    assert checker.trader({**K, "bid": 3.0, "ask": 5.0}, 100.0, cfg)["spread_badge"] == badges[-1]["name"]


def test_missing_iv_or_quote_gives_nulls_not_guesses():
    v = checker.trader({**K, "iv": None, "open_interest": None}, 100.0, on())
    assert v["delta"] is None and v["expected_move"] is None and v["open_interest"] is None
    assert v["spread_badge"] is not None                                               # quote alone is enough
    assert checker.trader({**K, "bid": None}, None, on())["spread_badge"] is None


def test_ticket_carries_the_block_only_when_on(tmp_path):
    days, _, _ = build_store(tmp_path)
    off = engine.run_day(make_cfg(), tmp_path, days[100], history(), log=lambda *_: None)
    assert all("trader" not in (t.get("checker") or {}) for t in off["tickets"])
    doc = engine.run_day(on(make_cfg()), tmp_path, days[100], history(), log=lambda *_: None)
    bets = [t for t in doc["tickets"] if t["call"] in ("CALL", "PUT")]
    assert bets and all("trader" in t["checker"] for t in bets)
