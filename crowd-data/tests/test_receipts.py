"""Past Results receipts: sessions, buckets, the paper log's entry/exit rules, move receipts hit logic, push chunks. Golden numbers first."""
import numpy as np
import pandas as pd

from crowd_data import receipts as RC
from crowd_data.config import load_config

CFG = load_config()
R = CFG["receipts"]
HOL = R["market_holidays"]


def chain(day="2026-12-23", spot=100.0, expiries=("2027-02-19", "2027-01-15")):
    rows = []
    for e in expiries:
        for ty in ("C", "P"):
            for k in (80, 90, 95, 100, 105, 110, 120):
                rows.append({"expiry": pd.Timestamp(e), "type": ty, "strike": float(k), "bid": 4.0, "ask": 4.4, "iv": 0.45, "open_interest": 500, "volume": 10})
    return pd.DataFrame(rows)


def test_sessions_skip_weekends_and_listed_holidays():
    assert str(RC.sessions_after("2026-12-23", 1, HOL).date()) == "2026-12-24"
    assert str(RC.sessions_after("2026-12-24", 1, HOL).date()) == "2026-12-28"       # Christmas Friday and the weekend
    assert str(RC.sessions_after("2026-12-23", 5, HOL).date()) == "2026-12-31"
    assert str(RC.sessions_after("2026-12-23", 10, HOL).date()) == "2027-01-08"                                   # Jan 1 is a holiday
    assert RC.sessions_between("2026-12-23", "2026-12-28", HOL) == 2


def test_buckets_follow_config_and_missing_rank_has_none():
    assert RC.bucket_of(24.9, R) == "cheap" and RC.bucket_of(25, R) == "mid" and RC.bucket_of(75, R) == "mid" and RC.bucket_of(75.1, R) == "expensive"
    assert RC.bucket_of(None, R) is None


def test_snapshot_logs_both_horizons_both_sides_two_strikes_at_the_ask():
    trades, skipped = RC.snapshot("NVDA", 100.0, chain(), "2026-12-23", 20.0, CFG)
    exp = {t["horizon"]: t["expiry"] for t in trades}
    assert exp["50d"] == "2027-02-19" and exp["30d"] == "2027-01-15"        # the monthly nearest each target
    assert len(trades) == 8 and len({t["id"] for t in trades}) == 8          # 2 horizons x Call/Put x 2 strikes
    t = [x for x in trades if x["horizon"] == "50d" and x["type"] == "C" and x["strike_key"] == "near"][0]
    assert t["entry_ask"] == 4.4 and t["strike"] == 100.0 and t["bucket"] == "cheap" and t["iv_rank"] == 20.0 and t["grades"] == {}
    assert t["id"] == "NVDA|2026-12-23|50d|C|near"


def test_snapshot_skips_a_leg_with_no_real_quote_never_fills_it():
    c = chain()
    c["bid"], c["ask"] = np.nan, np.nan
    trades, skipped = RC.snapshot("NVDA", 100.0, c, "2026-12-23", 20.0, CFG)
    assert trades == [] and any("no real quote" in s for s in skipped)
    assert RC.snapshot("NVDA", None, chain(), "2026-12-23", 20.0, CFG)[0] == []


def _trade():
    return {"id": "X", "ticker": "NVDA", "entry_date": "2026-12-23", "type": "C", "strike": 100.0, "expiry": "2027-02-19", "entry_ask": 4.0, "grades": {}}


def test_grading_uses_the_bid_on_the_due_session_and_never_regrades():
    tr = _trade()
    c = chain()
    c.loc[(c["type"] == "C") & (c["strike"] == 100.0), "bid"] = 5.0
    assert not RC.grade_trade(tr, c, "2026-12-23", CFG)                       # nothing is due on the entry day
    assert RC.grade_trade(tr, c, "2026-12-24", CFG)                           # +1 session
    assert tr["grades"]["1"] == {"status": "graded", "date": "2026-12-24", "bid": 5.0, "ret_pct": 25.0, "late_sessions": 0}
    c.loc[c["type"] == "C", "bid"] = 1.0
    assert not RC.grade_trade(tr, c, "2026-12-24", CFG)                       # +1 is final
    assert tr["grades"]["1"]["bid"] == 5.0
    assert "5" not in tr["grades"]


def test_no_quote_waits_within_grace_then_is_marked_missed_not_filled():
    tr = _trade()
    empty = chain().iloc[0:0]
    assert not RC.grade_trade(tr, empty, "2026-12-24", CFG)                   # due day, no quote: still open
    assert RC.grade_trade(tr, empty, "2026-12-31", CFG)                       # far past the grace: missed
    assert tr["grades"]["1"]["status"] == "missed" and "ret_pct" not in tr["grades"]["1"]
    late = _trade()
    c = chain()
    assert RC.grade_trade(late, c, "2026-12-28", CFG)                         # one session late, inside the grace: graded and says how late
    assert late["grades"]["1"]["late_sessions"] == 1


def _bars(n=200, step=0.01):
    d = pd.date_range("2025-01-02", periods=n, freq="B")
    c = 100 * np.cumprod(1 + np.where(np.arange(n) % 2 == 0, step, -step))
    return pd.DataFrame({"date": d, "close": c, "adj_close": c})


def test_iv_rows_hit_rules_cheap_beats_priced_expensive_stays_under_mid_never_counted():
    d = RC.ET._prep(_bars(300))
    dates = d["date"][:260]
    iv = np.concatenate([np.linspace(0.6, 0.2, 130), np.linspace(0.2, 0.9, 130)])
    ivf = pd.DataFrame({"date": dates, "iv30": iv})
    rows = RC.iv_rows("NVDA", d, ivf, CFG["iv30"], R)
    assert rows and all(r["horizon_days"] == 5 for r in rows)
    gaps = [(pd.Timestamp(b["date"]) - pd.Timestamp(a["date"])).days for a, b in zip(rows, rows[1:])]
    assert min(gaps) >= 7                                                     # one reading per 5 sessions: windows never overlap
    for r in rows:
        if r["kind"] == "iv_mid":
            assert r["hit"] is None
        elif r["kind"] == "iv_cheap":
            assert r["hit"] == (r["actual_pct"] >= r["expected_pct"])
        else:
            assert r["hit"] == (r["actual_pct"] < r["expected_pct"])


def test_earnings_day_hit_is_the_real_move_against_big_x_usual_days():
    d = RC.ET._prep(_bars(200, 0.01))
    i = 120
    d.loc[i, "r"] = 0.08
    rows = RC.day_rows("NVDA", d, [("earnings", d["date"].iloc[i]), ("cpi", d["date"].iloc[5])], R)
    assert len(rows) == 1                                                     # day 5 has no 60-session usual day yet: not graded, not guessed
    r = rows[0]
    assert r["kind"] == "earnings" and r["hit"] is True and r["actual_pct"] == 8.0 and r["expected_pct"] == round(1.0 * R["big_x"], 2)


def test_push_is_chunked_and_needs_a_token(monkeypatch):
    sent = []

    class Resp:
        status_code, text = 201, "ok"

    def post(url, json=None, timeout=None, headers=None):
        sent.append((url, json, headers))
        return Resp()
    monkeypatch.delenv(CFG["signals"]["push"]["token_env"], raising=False)
    assert RC.push(CFG, [], [], post=post)[0] is False
    monkeypatch.setenv(CFG["signals"]["push"]["token_env"], "secret")
    cfg = {**CFG, "receipts": {**R, "push_chunk": 2}}
    ok, msg = RC.push(cfg, [{"a": i} for i in range(5)], [{"b": 1}], post=post)
    assert ok and len(sent) == 4 and sent[0][0].endswith("/api/receipts/sync") and sent[0][2]["Authorization"] == "Bearer secret"


def test_after_pull_writes_once_and_keeps_new_rows_dirty_until_sent(tmp_path):
    cfg = {**CFG}
    pulled = {"NVDA": (100.0, chain())}
    a = RC.after_pull(tmp_path, cfg, pulled, "2026-12-23", {"NVDA": 80.0})
    assert a["added"] == 8 and a["graded"] == 0
    b = RC.after_pull(tmp_path, cfg, pulled, "2026-12-23", {"NVDA": 80.0})
    assert b["added"] == 0                                                    # the same day is never snapshotted twice
    rows = RC.dirty_trades(tmp_path, cfg)
    assert len(rows) == 8 and rows[0]["bucket"] == "expensive"
    RC.mark_clean(tmp_path, cfg, {t["id"] for t in rows})
    assert RC.dirty_trades(tmp_path, cfg) == []
    c = RC.after_pull(tmp_path, cfg, pulled, "2026-12-24", {"NVDA": 80.0})
    assert c["graded"] == 8 and c["added"] == 8                              # yesterday's 8 got their +1 grade; today's 8 were snapshotted
    assert len(RC.dirty_trades(tmp_path, cfg)) == 16


def test_base_close_is_the_close_the_percent_is_measured_from_or_none():
    d = pd.DataFrame({"date": pd.date_range("2026-12-01", periods=3), "c": [100.0, 102.5, np.nan]})
    assert RC.base_close(d, 1) == 102.5
    assert RC.base_close(d, 2) is None and RC.base_close(d, -1) is None and RC.base_close(d, 9) is None
