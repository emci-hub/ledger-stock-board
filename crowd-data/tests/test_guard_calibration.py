import copy
import json

import pandas as pd

from crowd_data.config import load_config
from crowd_data.core import calibration, guard

CFG = load_config()


def tk(i, ret, picked=True, double=30.0, breakeven=50.0, result=None):
    return {"id": f"t{i}", "call": "CALL", "status": "closed", "signal_date": f"2024-01-{i + 1:02d}",
            "judge": {"picked": picked}, "odds": {"double": double, "breakeven": breakeven, "lose_most": 40.0},
            "outcome": {"return_pct": ret, "result": result or ("target" if ret >= 100 else "stop" if ret <= -50 else "timeout"),
                        "exit_date": f"2024-02-{i + 1:02d}"}}


def test_five_straight_losing_picks_pause_and_resume_clears():
    n = CFG["signals"]["guard"]["max_losing_streak"]
    led = {t["id"]: t for t in [tk(0, 120)] + [tk(i, -60) for i in range(1, n + 1)]}
    s = guard.pause_state(led, CFG)
    assert s["paused"] and s["losing_streak"] == n
    led["shadow"] = tk(n + 1, 300, picked=False)                      # a shadow win doesn't end the streak
    assert guard.pause_state(led, CFG)["paused"]
    s2 = guard.pause_state(led, CFG, resume=pd.Timestamp(f"2024-01-{n + 1:02d}"))
    assert not s2["paused"] and s2["losing_streak"] == 0


def test_one_short_of_the_streak_does_not_pause():
    n = CFG["signals"]["guard"]["max_losing_streak"]
    led = {t["id"]: t for t in [tk(i, -10) for i in range(n - 1)]}
    assert not guard.pause_state(led, CFG)["paused"]


def test_apply_pause_turns_picks_into_shadows_and_keeps_them():
    ts = [{"judge": {"picked": True, "reason": "x"}}, {"judge": {"picked": False, "reason": "y"}}]
    guard.apply_pause(ts, {"paused": True, "reasons": ["5 losing picks in a row"]})
    assert not any(t["judge"]["picked"] for t in ts) and "auto-paused" in ts[0]["judge"]["reason"]
    assert ts[1]["judge"]["reason"] == "y"


def test_calibration_table_and_drift():
    c = CFG["signals"]["calibration"]
    # says 30% doubles, but every one of them doubled: miscalibrated
    ts = [tk(i % 28, 150, double=30.0) for i in range(c["min_cases"])]
    for i, t in enumerate(ts):
        t["id"] = f"x{i}"
    pairs = calibration.pairs_from_tickets(ts, CFG)
    tab = calibration.table(pairs, CFG)
    row = tab[(tab["line"] == "double")].iloc[0]
    assert row["n"] == c["min_cases"] and row["actual"] == 100.0 and row["gap"] == 70.0
    dr = calibration.drift(pairs, CFG)
    assert dr["double"]["drift"]
    led = {t["id"]: t for t in ts}
    assert any("drifted" in r for r in guard.pause_state(led, CFG)["reasons"])
    assert "DRIFT" in calibration.to_markdown(tab, dr)


def test_too_few_cases_never_calls_drift():
    pairs = calibration.pairs_from_tickets([tk(0, 150, double=5.0)], CFG)
    assert not calibration.drift(pairs, CFG)["double"]["drift"]


def test_engine_run_carries_pause_and_picks_nothing(tmp_path):
    import test_core as tc
    tc.REGISTRY.update(test_every_day=tc._every_day)
    try:
        days, _, _ = tc.build_store(tmp_path)
        doc = tc.engine.run_day(tc.make_cfg(), tmp_path, days[100], tc.history(), log=lambda *_: None,
                                pause={"paused": True, "reasons": ["5 losing picks in a row"], "losing_streak": 5,
                                       "resume_after": None})
    finally:
        tc.REGISTRY.pop("test_every_day", None)
    assert doc["tickets"] and not any(t["judge"]["picked"] for t in doc["tickets"])
    assert doc["health"]["pause"]["paused"] and json.loads(tc.dumps(doc))["health"]["pause"]["losing_streak"] == 5
