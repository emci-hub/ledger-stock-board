"""Core engine on a synthetic store: tickets, odds, judge, health, closing, ledger, push payload."""
import copy
import json
import math

import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.core import checker, engine
from crowd_data.core.closing import close_ticket
from crowd_data.core.ticket import dumps, validate
from crowd_data.strategies import REGISTRY

BASE = load_config()


def _every_day(stock, p, ctx=None):
    s = stock.sort_values("date")
    return pd.DataFrame({"date": pd.to_datetime(s["date"]).values, "direction": p.get("direction", "C")})


def _both(stock, p, ctx=None):
    d = pd.to_datetime(stock["date"]).values
    return pd.DataFrame({"date": np.concatenate([d, d]), "direction": ["C"] * len(d) + ["P"] * len(d)})


@pytest.fixture(autouse=True)
def _test_strategies():
    """Registered only while these tests run, so the look-ahead suite never sees them."""
    REGISTRY.update(test_every_day=_every_day, test_both_ways=_both)
    yield
    REGISTRY.pop("test_every_day", None)
    REGISTRY.pop("test_both_ways", None)


def make_cfg(enabled=("test_every_day",)):
    cfg = copy.deepcopy(BASE)
    cfg["strategies"]["enabled"] = list(enabled)
    for n in enabled:
        cfg["strategies"].setdefault(n, {})
    return cfg


def fridays(start, end):
    return pd.date_range(start, end, freq="W-FRI")


def build_store(root, n=160, start="2024-01-02", drop_options_on=None):
    days = pd.bdate_range(start, periods=n)
    close = np.linspace(100, 120, n)
    stock = pd.DataFrame({"date": days, "open": close, "high": close * 1.01, "low": close * 0.99, "close": close,
                          "volume": 1e6, "adj_close": close, "adj_high": close * 1.01, "adj_low": close * 0.99,
                          "adj_volume": 1e6, "ticker": "SPY"})
    (root / "store" / "stocks").mkdir(parents=True)
    stock.to_parquet(root / "store" / "stocks" / "SPY.parquet")
    rows = []
    exps = fridays(start, days[-1] + pd.Timedelta(days=70))
    for d, c in zip(days, close):
        if drop_options_on is not None and d == pd.Timestamp(drop_options_on):
            continue
        for e in exps:
            dte = (e - d).days
            if not 5 <= dte <= 60:
                continue
            for k in np.arange(90, 135, 5.0):
                for t in ("C", "P"):
                    intrinsic = max(c - k, 0) if t == "C" else max(k - c, 0)
                    bid = round(intrinsic + 0.02 * dte, 2)
                    rows.append({"date": d, "ticker": "SPY", "expiry": e, "strike": k, "type": t, "bid": bid,
                                 "ask": bid + 0.1, "mid": bid + 0.05, "volume": np.nan, "open_interest": 100.0,
                                 "iv": 0.2, "delta": 0.5, "underlying_close": c, "dte": dte, "source": "lambdaclass"})
    o = pd.DataFrame(rows)
    od = root / "store" / "options" / "lambdaclass" / "SPY"
    od.mkdir(parents=True)
    for y, g in o.groupby(o["date"].dt.year):
        g.to_parquet(od / f"{y}.parquet")
    pd.DataFrame({"ticker": ["SPY"], "tier": ["FULL"]}).to_parquet(root / "store" / "tickers.parquet")
    return days, stock, o


def history(strategy="test_every_day", n=60, mean=8.0, exit_year=2023, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for bucket in ("dte_7_14", "dte_30_45"):
        for direction in ("C", "P"):
            r = rng.normal(mean, 40, n)
            rows.append(pd.DataFrame({
                "strategy": strategy, "bucket": bucket, "direction": direction,
                "exit_date": pd.date_range(f"{exit_year}-01-03", periods=n, freq="5D"),
                "return_pct": r, "outcome": np.where(r >= 100, "target", np.where(r <= -50, "stop", "timeout")),
                "max_multiple_if_held": rng.uniform(0.2, 6, n)}))
    return pd.concat(rows, ignore_index=True)


def test_run_day_writes_valid_tickets_with_odds_fire_line_and_one_pick(tmp_path):
    days, _, _ = build_store(tmp_path)
    cfg = make_cfg()
    doc = engine.run_day(cfg, tmp_path, days[100], history(), log=lambda *_: None)
    ts = doc["tickets"]
    assert doc["health"]["ok"] and doc["paper_only"] is True
    assert {t["specialist"] for t in ts} == set(cfg["signals"]["specialists"])
    assert all(validate(t) == [] for t in ts)
    assert sum(t["judge"]["picked"] for t in ts) == 1                           # one pick per ticker per day
    t = ts[0]
    assert t["desk"] == "Crowd Signal" and t["call"] == "CALL" and t["status"] == "open"
    assert t["odds"]["n"] == 60 and t["odds"]["enough"] and t["odds"]["basis"] == "strategy_direction"
    assert set(t["odds"]["fire"]) == {"n", "x2", "x3", "x5"} and t["odds"]["fire"]["n"] == 60
    fee = cfg["labels"]["fee_per_contract"] / cfg["labels"]["contract_multiplier"]
    c = t["contract"]
    assert t["checker"]["breakeven_price"] == pytest.approx(c["strike"] + c["ask"] + fee)
    assert t["personality"]["label"] in ("Calm", "Mover")
    assert json.loads(dumps(doc))["tickets"][0]["id"] == t["id"]


def test_ticket_carries_only_real_recent_closes_for_the_chart(tmp_path):
    days, _, _ = build_store(tmp_path)
    cfg = make_cfg()
    n = cfg["signals"]["chart"]["closes_days"]
    t = engine.run_day(cfg, tmp_path, days[100], history(), log=lambda *_: None)["tickets"][0]
    closes = t["chart"]["closes"]
    assert len(closes) == n and closes[-1]["date"] == str(pd.Timestamp(days[100]).date())
    assert closes[-1]["close"] == pytest.approx(t["underlying_close"])
    assert [c["date"] for c in closes] == sorted(c["date"] for c in closes)
    off = make_cfg()
    off["signals"]["chart"]["closes_days"] = 0
    assert engine.run_day(off, tmp_path, days[100], history(), log=lambda *_: None)["tickets"][0]["chart"] == {"closes": []}


def test_holdout_cases_never_count_in_odds():
    from crowd_data.core.odds import usable_history
    cfg = make_cfg()
    leak = history(mean=500.0, exit_year=2026, seed=9)                         # exits inside the locked holdout
    hist = usable_history(pd.concat([history(), leak]), "2027-06-01", cfg)     # a run AFTER the holdout year
    assert len(hist) == len(history())
    assert (pd.to_datetime(hist["exit_date"]) < pd.Timestamp(cfg["training"]["holdout_start"])).all()


def test_thin_history_means_nothing_is_picked(tmp_path):
    days, _, _ = build_store(tmp_path)
    doc = engine.run_day(make_cfg(), tmp_path, days[100], history(n=5), log=lambda *_: None)
    assert doc["tickets"] and not any(t["judge"]["picked"] for t in doc["tickets"])
    assert all("too few past cases" in t["judge"]["reason"] for t in doc["tickets"])


def test_conflicting_directions_are_both_logged_and_marked(tmp_path):
    days, _, _ = build_store(tmp_path)
    cfg = make_cfg(("test_both_ways",))
    doc = engine.run_day(cfg, tmp_path, days[100], history("test_both_ways"), log=lambda *_: None)
    calls = {t["call"] for t in doc["tickets"]}
    assert calls == {"CALL", "PUT"}
    assert all(t["judge"]["conflict"] and t["judge"]["conflict_with"] for t in doc["tickets"])
    assert sum(t["judge"]["picked"] for t in doc["tickets"]) == 1


def test_missing_quotes_is_a_data_problem_not_a_guess(tmp_path):
    days, _, _ = build_store(tmp_path, drop_options_on="2024-05-21")
    doc = engine.run_day(make_cfg(), tmp_path, "2024-05-21", history(), log=lambda *_: None)
    assert doc["tickets"] == []
    assert not doc["health"]["ok"] and "SPY" in doc["health"]["data_problems"]


def test_ticket_closes_only_when_exit_is_known(tmp_path):
    days, stock, opts = build_store(tmp_path)
    cfg = make_cfg()
    doc = engine.run_day(cfg, tmp_path, days[60], history(), log=lambda *_: None)
    t = next(x for x in doc["tickets"] if x["specialist"] == "expiry_30_45")
    assert close_ticket(t, opts, stock, days[61], cfg) is None                  # entry day: exit not known yet
    late = close_ticket(t, opts, stock, days[-1], cfg)
    assert late and late["status"] == "closed" and late["outcome"]["entry_date"] == str(days[61].date())
    assert late["outcome"]["result"] in ("target", "stop", "timeout")
    assert late["outcome"]["return_pct"] is not None


def test_no_trade_closes_with_what_the_stock_did_next(tmp_path):
    days, stock, opts = build_store(tmp_path)
    t = {"id": "x", "call": "NO TRADE", "specialist": "expiry_7_14", "signal_date": str(days[60].date())}
    assert close_ticket(t, opts, stock, days[61], make_cfg()) is None
    u = close_ticket(t, opts, stock, days[-1], make_cfg())
    assert u["outcome"]["result"] == "no_trade" and u["outcome"]["underlying_move_pct"] > 0


def test_ledger_first_write_wins_and_closes_apply(tmp_path):
    days, _, _ = build_store(tmp_path)
    doc = engine.run_day(make_cfg(), tmp_path, days[60], history(), log=lambda *_: None)
    engine.save_run(doc, tmp_path)
    tid = doc["tickets"][0]["id"]
    again = copy.deepcopy(doc)
    again["as_of"] = "2099-01-01"
    again["tickets"][0]["call"] = "PUT"                                         # a later rewrite attempt
    again["updates"] = [{"id": tid, "status": "closed", "outcome": {"result": "target"}}]
    engine.save_run(again, tmp_path)
    led = engine.load_ledger(tmp_path)
    assert led[tid]["call"] == "CALL" and led[tid]["status"] == "closed"


def test_push_payload_merges_updates_and_validates(tmp_path):
    import push_signals
    days, _, _ = build_store(tmp_path)
    doc = engine.run_day(make_cfg(), tmp_path, days[60], history(), log=lambda *_: None)
    engine.save_run(doc, tmp_path)
    up = tmp_path / "signals" / "updates"
    up.mkdir(parents=True)
    (up / f"{doc['as_of']}.json").write_text(json.dumps({"updates": [{"id": "abc", "status": "closed"}]}))
    p = push_signals.build_payload(tmp_path, doc["as_of"])
    assert len(p["tickets"]) == len(doc["tickets"]) and p["updates"][0]["id"] == "abc"


def test_checker_put_math_and_nulls():
    cfg = make_cfg()
    fee = cfg["labels"]["fee_per_contract"] / cfg["labels"]["contract_multiplier"]
    out = checker.check({"type": "P", "strike": 100.0, "bid": 4.0, "ask": 4.2, "dte": 30}, 98.0, cfg)
    assert out["breakeven_price"] == pytest.approx(100 - 4.2 - fee)
    assert out["intrinsic"] == 2.0 and out["tax_per_share"] == pytest.approx(2.2)
    assert out["max_loss"] == pytest.approx((4.2 + fee) * 100)
    assert checker.check({"type": "P", "strike": 100.0, "ask": None}, 98.0, cfg)["breakeven_price"] is None


def test_validate_and_nan_become_null():
    assert "paper_only must be true" in validate({"paper_only": False})
    assert json.loads(dumps({"x": math.nan}))["x"] is None


def test_failure_payload_is_a_valid_empty_run_with_no_local_path():
    import push_signals
    cfg = make_cfg()
    cap = cfg["signals"]["push"]["failure_reason_max_chars"]
    reason = "C:\\Users\\someone\\x " + "y" * (cap * 2)
    p = push_signals.failure_payload(cfg, "2026-12-09", "signals", reason)
    assert p["schema"] == engine.RUN_SCHEMA and p["paper_only"] is True
    assert p["tickets"] == [] and p["updates"] == []
    f = p["health"]["run_failed"]
    assert p["health"]["ok"] is False and f["step"] == "signals" and len(f["reason"]) == cap
    assert f["log"] == "logs/daily_2026-12-09.log"


def test_stock_list_dial_records_every_checked_ticker(tmp_path):
    days, _, _ = build_store(tmp_path)
    cfg = make_cfg(("test_every_day", "cp_near_52w_high"))
    assert "checked" not in engine.run_day(cfg, tmp_path, days[100], history(), log=lambda *_: None)["health"]
    cfg["signals"]["ticker_board"]["enabled"] = True
    doc = engine.run_day(cfg, tmp_path, days[100], history(), log=lambda *_: None)
    ch = doc["health"]["checked"]
    assert set(ch) == {t["ticker"] for t in doc["tickets"]}
    row = next(iter(ch.values()))
    assert row["status"] == "signal" and row["picked"]["call"] == "CALL"
    by = {r["setup"]: r for r in row["setups"]}
    assert by["test_every_day"]["fired"] is True and by["cp_near_52w_high"]["fired"] is False
    assert by["cp_near_52w_high"]["off"] == "less than a year of prices"          # 160 days of store: says why
