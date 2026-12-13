"""Paper desk C6: the page document comes only from the ledger; nothing closed means null, never zero."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from crowd_data import paper_desk_doc as DOC
from crowd_data import paper_trader as PT
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

CFG = load_config()
S = PT.T(CFG)
NOW = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)


def test_empty_models_show_null_not_zero(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    L.add_seat(seat="live", model_id="m1", status="active", at=NOW)
    doc = DOC.build(L, CFG, "2026-12-14")
    row = doc["scoreboard"][0]
    assert doc["schema"] == DOC.SCHEMA and doc["paper_only"] is True
    assert row["pnl"] is None and row["win_rate"] is None and row["cash"] is None and row["brier"] is None


def test_card_lists_trades_and_no_trades_for_active_models(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    L.add_seat(seat="live", model_id="m1", status="active", at=NOW)
    L.add_seat(seat="shadow", model_id="m2", status="retired", at=NOW)
    q = pd.DataFrame([dict(expiry="2027-01-15", type="C", strike=100.0, bid=4.0, ask=4.2, iv=0.5, open_interest=100.0, volume=1.0)])
    sid = L.add_snapshot(ticker="NVDA", taken_at=NOW, source="y", spot=101.0, n_raw=1, n_kept=1, drops={})
    L.add_quotes(sid, q)
    iv = 5.0 / (100 * (S["reaction_sessions"] / 252) ** 0.5 * 0.8)
    rows = pd.DataFrame([dict(ticker="NVDA", p_up=0.9, expected_move_pct=40.0, iv=iv), dict(ticker="AMD", p_up=0.5, expected_move_pct=40.0, iv=iv)])
    PT.run_day(L, "m1", rows, NOW, S)
    doc = DOC.build(L, CFG, "2026-12-14")
    calls = {c["ticker"]: c for c in doc["card"]}
    assert calls["NVDA"]["call"] == "CALL" and calls["NVDA"]["strike"] == 100.0 and "sell when the bid reaches" in calls["NVDA"]["exit"]
    assert calls["AMD"]["call"] == "NO TRADE" and calls["AMD"]["why"]
    assert {r["model_id"]: r["status"] for r in doc["scoreboard"]} == {"m1": "active", "m2": "retired"}
    assert all(c["model_id"] == "m1" for c in doc["card"])          # a retired model puts nothing on the card
