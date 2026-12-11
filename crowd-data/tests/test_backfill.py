"""Backfill: own total cap summed over 'backfill' runs, reason prefix, version check; daily run unaffected by it."""
import copy
import json

import pandas as pd

from crowd_data import backfill as BF, daily as DY, filing_ai as FA
from crowd_data.config import load_config

CFG = load_config()


def _runs(tmp_path, runs):
    d = tmp_path / "store" / "filings_ai"
    d.mkdir(parents=True, exist_ok=True)
    (d / "_runs.json").write_text(json.dumps({"runs": runs}))


def _cands(monkeypatch, n=3):
    monkeypatch.setattr(FA, "candidates", lambda cfg, root, t: pd.DataFrame(
        {"ticker": t, "accession": [f"a{i}" for i in range(n)], "filed": pd.Timestamp("2026-01-05"), "items": "2.02", "severity": 0.0}))
    monkeypatch.setattr(FA, "read_labels", lambda root, t: None)


def cfg_on(**kw):
    c = copy.deepcopy(CFG)
    c["driver_lab"]["backfill"].update(kw)
    return c


def test_cap_default_and_dial_free():
    assert CFG["driver_lab"]["backfill"]["total_cap_usd"] == 114.0


def test_spend_counts_only_backfill_runs(tmp_path):
    _runs(tmp_path, [{"reason": "backfill pilot", "spent_usd": 2.0}, {"reason": "daily run", "spent_usd": 0.5},
                     {"reason": "backfill rest", "spent_usd": 10.0}, {"reason": None, "spent_usd": 99}])
    assert BF.spent_so_far(tmp_path) == 12.0 and BF.remaining(CFG, tmp_path) == 102.0


def test_reason_prefix_required(monkeypatch, tmp_path):
    _cands(monkeypatch)
    ok, lines, _ = BF.gate(CFG, tmp_path, ["ON"], "pilot", True)
    assert not ok and any("backfill" in l and "REFUSED" in l for l in lines)
    ok, _, _ = BF.gate(CFG, tmp_path, ["ON"], "backfill pilot", True)
    assert ok


def test_estimate_over_remaining_refused(monkeypatch, tmp_path):
    _cands(monkeypatch, n=100)
    _runs(tmp_path, [{"reason": "backfill", "spent_usd": 113.9}])
    ok, lines, _ = BF.gate(CFG, tmp_path, ["ON"], "backfill rest", True)
    assert not ok and any("over the cap" in l for l in lines)


def test_dry_run_without_confirm(monkeypatch, tmp_path):
    _cands(monkeypatch)
    ok, lines, _ = BF.gate(CFG, tmp_path, ["ON"], "backfill pilot", False)
    assert not ok and "DRY RUN" in lines[-1]


def test_wrong_version_refused(monkeypatch, tmp_path):
    _cands(monkeypatch)
    ok, lines, _ = BF.gate(cfg_on(expect_prompt_id="x"), tmp_path, ["ON"], "backfill", True)
    assert not ok and any("expected" in l for l in lines)


def test_backfill_run_does_not_block_daily(tmp_path):
    _runs(tmp_path, [{"at": "2026-12-11T20:00:00+00:00", "reason": "backfill pilot"}])
    assert not DY.ran_today(tmp_path, "2026-12-11")
    _runs(tmp_path, [{"at": "2026-12-11T20:00:00+00:00", "reason": "daily run 2026-12-11"}])
    assert DY.ran_today(tmp_path, "2026-12-11")


def test_run_lock_is_exclusive_and_released(tmp_path):
    import pytest
    with BF.run_lock(tmp_path):
        with pytest.raises(BF.Busy):
            with BF.run_lock(tmp_path):
                pass
    with BF.run_lock(tmp_path):
        pass
