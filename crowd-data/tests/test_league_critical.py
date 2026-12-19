"""Critical-dates board: seeded manual rows carry source + date added, approximate dates are never turned into a day, clusters warn without a direction, the morning read is unchanged."""
import copy

import pandas as pd

from crowd_data import league_critical as CR
from crowd_data import league_morning as LM
from crowd_data import league_timeline as TL
from crowd_data.config import load_config
from test_league_morning import _world

CFG = load_config()
NOW = pd.Timestamp("2026-12-14 15:00", tz="UTC")


def test_seeded_rows_load_with_source_and_added_and_skip_rows_without():
    rows = TL.critical_rows(CFG)
    assert len(rows) >= 9 and all("added" in r["source_text"] and "manual" in r["source_text"] for r in rows)
    assert any(r["precision"] == "window" and r["date_end"] for r in rows) and any(r["when_text"] == "late Feb" for r in rows)


def test_board_end_to_end_next_date_days_away_stamp_and_no_day_for_approx(tmp_path):
    cfg = _world(tmp_path)
    doc = LM.build(tmp_path, cfg, NOW)
    cal = doc["calendar"]
    assert cal.get("error") is None, cal
    n = cal["by_ticker"]["NVDA"]
    h = [i for i in n["items"] if i["lands"] == "2026-12-17"]
    assert len(h) == 1 and h[0]["days_away"] == 3 and h[0]["state"] == "wait" and h[0]["manual"] and "added 2026-12-15" in h[0]["source"]   # the config twin of this hearing is not shown twice
    assert n["next"]["days_away"] >= 0 and n["next"]["lands"] == n["items"][0]["lands"]
    ap = [i for i in n["items"] if i["approx"]]
    assert ap and all(i["implied_pct"] is None for i in ap)                           # no implied move for 'late Feb'
    assert any(i["when_text"] == "June-July" and i["date_end"] == "2027-07-31" for i in n["items"])
    assert [i["lands"] for i in cal["all"]] == sorted(i["lands"] for i in cal["all"])  # one combined calendar, sorted by date
    # the two-day morning timeline did not grow: the seeded far dates are NOT in it
    assert not any(e.get("when_text") for e in doc["timeline"]["by_ticker"].get("NVDA", {"events": []})["events"])


def test_cluster_warns_without_direction():
    items = [{"lands": d, "approx": False, "label": l} for d, l in [("2026-12-17", "a"), ("2026-12-18", "b"), ("2026-12-23", "c"), ("2027-02-20", "d")]]
    cl = CR.clusters(items, CFG)
    assert len(cl) == 1 and cl[0]["items"] == 3 and "no direction" in cl[0]["text"]
    assert CR.clusters([{**i, "approx": True} for i in items], CFG) == []                # approximate dates never stack


def test_implied_move_carries_its_expiry_so_the_page_can_say_what_it_is_priced_to():
    e = {"ticker": "NVDA", "lands": "2027-01-08", "date": "2027-01-08", "label": "Suit hearing", "kind": "binary", "state": "wait", "source": "manual",
         "implied": {"pct": 9.8, "expiry": "2027-01-16", "asof": "2026-12-18"}}
    s = CR.summarise(e, pd.Timestamp("2026-12-19"))
    assert s["implied_pct"] == 9.8 and s["implied_to"] == "2027-01-16" and s["implied_asof"] == "2026-12-18"
    assert CR.summarise({**e, "implied": None}, pd.Timestamp("2026-12-19"))["implied_to"] is None
