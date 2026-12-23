"""Paper desk C1: Yahoo chain snapshot filters + append-only ledger. Thresholds come from config, never copied here."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pandas as pd
import pytest

from crowd_data import chain_snapshot as CS
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

CFG = load_config()
S = CFG["paper_desk"]["chain"]
NOW = datetime(2026, 12, 14, 21, 30, tzinfo=timezone.utc)


def _row(**kw):
    base = dict(expiry="2027-01-15", type="C", strike=100.0, bid=4.0, ask=4.2, iv=0.5, open_interest=S["min_open_interest"] + 1, volume=10.0)
    base.update(kw)
    return base


def _chain(*rows):
    return pd.DataFrame(list(rows))


def test_good_row_is_kept():
    kept, drops = CS.filter_chain(_chain(_row()), spot=100.0, today=NOW.date(), S=S)
    assert len(kept) == 1 and sum(drops.values()) == 0


@pytest.mark.parametrize("kw,reason", [
    (dict(bid=0.0), "zero_bid"),
    (dict(bid=None), "missing_quote"),
    (dict(ask=None), "missing_quote"),
    (dict(bid=5.0, ask=4.0), "crossed"),
    (dict(open_interest=None), "low_open_interest"),
    (dict(iv=S["max_iv"] + 1), "absurd_iv"),
    (dict(iv=None), "absurd_iv"),
    (dict(bid=1.0, ask=1.0 * (1 + 2 * S["max_spread_pct"] / 100)), "wide_spread"),
    (dict(strike=100.0 * (1 + 2 * S["max_moneyness_pct"] / 100)), "far_from_money"),
    (dict(expiry="2026-12-13"), "dte_out_of_window"),
    (dict(expiry="2030-01-15"), "dte_out_of_window"),
])
def test_bad_rows_are_dropped_with_a_reason(kw, reason):
    kept, drops = CS.filter_chain(_chain(_row(**kw)), spot=100.0, today=NOW.date(), S=S)
    assert kept.empty
    assert drops[reason] == 1


def test_no_spot_keeps_nothing_never_guesses():
    kept, drops = CS.filter_chain(_chain(_row()), spot=None, today=NOW.date(), S=S)
    assert kept.empty and drops["no_spot"] == 1


def test_ledger_is_append_only(tmp_path):
    L = Ledger(tmp_path / "ledger.sqlite")
    sid = L.add_snapshot(ticker="NVDA", taken_at=NOW, source="yahoo", spot=100.0, n_raw=1, n_kept=1, drops={})
    L.add_quotes(sid, _chain(_row()))
    with pytest.raises(sqlite3.DatabaseError):
        L.raw.execute("UPDATE chain_snapshots SET spot=1")
    with pytest.raises(sqlite3.DatabaseError):
        L.raw.execute("DELETE FROM chain_quotes")
    for table in L.TABLES:
        if L.count(table) == 0:       # a row trigger has nothing to refuse on an empty table
            continue
        with pytest.raises(sqlite3.DatabaseError):
            L.raw.execute(f"DELETE FROM {table}")


def test_ledger_has_every_constitution_table(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    for t in ("chain_snapshots", "chain_quotes", "paper_trades", "trade_outcomes", "no_trade_calls", "no_trade_grades",
              "bankroll_events", "model_seats", "promotions"):
        assert t in L.TABLES


def test_trade_is_logged_before_outcome_and_outcome_needs_trade(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    with pytest.raises(sqlite3.DatabaseError):      # outcome for a trade that was never logged
        L.add_outcome(trade_id=1, closed_at=NOW, exit_price=1.0, reason="expiry")
    tid = L.add_trade(model_id="seed", ticker="NVDA", side="CALL", strike=100.0, expiry="2027-01-15",
                      entry_bid=4.0, entry_ask=4.2, contracts=1, costs=1.3, logged_at=NOW, snapshot_id=None)
    L.add_outcome(trade_id=tid, closed_at=NOW, exit_price=8.0, reason="double")
    with pytest.raises(sqlite3.DatabaseError):      # one outcome per trade
        L.add_outcome(trade_id=tid, closed_at=NOW, exit_price=9.0, reason="expiry")


def test_run_snapshot_pulls_each_ticker_once_with_the_gap_and_logs_failures(tmp_path):
    calls, sleeps = [], []

    def fetcher(t):
        calls.append(t)
        if t == "BAD":
            raise RuntimeError("no chain")
        return 100.0, _chain(_row(), _row(bid=0.0))

    L = Ledger(tmp_path / "l.sqlite")
    res = CS.run_snapshot(["NVDA", "BAD", "AMD"], fetcher, L, S, now=NOW, sleep=sleeps.append)
    assert calls == ["NVDA", "BAD", "AMD"]
    assert sleeps and all(s == S["gap_seconds"] for s in sleeps) and len(sleeps) == 2
    assert res["ok"] == ["NVDA", "AMD"] and list(res["failed"]) == ["BAD"]
    assert L.count("chain_snapshots") == 3          # the failure is logged too (n_kept 0)
    assert L.count("chain_quotes") == 2             # one kept row per good ticker


def test_same_ticker_same_day_is_not_pulled_twice(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    CS.run_snapshot(["NVDA"], lambda t: (100.0, _chain(_row())), L, S, now=NOW, sleep=lambda s: None)
    calls = []
    res = CS.run_snapshot(["NVDA"], lambda t: calls.append(t) or (100.0, _chain(_row())), L, S, now=NOW, sleep=lambda s: None)
    assert calls == [] and res["skipped"] == ["NVDA"]


def test_universe_is_the_ai_complex_only():
    tickers = CS.snapshot_tickers(CFG)
    assert "NVDA" in tickers and "JPM" not in tickers and "SPY" not in tickers
