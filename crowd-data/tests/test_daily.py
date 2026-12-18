"""Daily path: free listing of new unlabelled 8-Ks, and the capped one-run-per-day AI gate. No API, no network."""
import copy
import json

import pandas as pd

from crowd_data import daily as DY, filing_ai as FA
from crowd_data.config import load_config

CFG = load_config()


def cfg_on(**kw):
    c = copy.deepcopy(CFG)
    c["driver_lab"]["daily"]["enabled"] = True
    c["driver_lab"]["daily"]["cap_usd"] = 1.0       # the committed cap is null since 2026-12-17; these tests exercise the gate mechanics
    c["driver_lab"]["daily"].update(kw)
    return c


def _cands(monkeypatch, rows):
    monkeypatch.setattr(FA, "candidates", lambda cfg, root, t: pd.DataFrame(
        [r for r in rows if r["ticker"] == t], columns=["ticker", "accession", "filed", "items", "severity"]))
    monkeypatch.setattr(FA, "read_labels", lambda root, t: None)


def _r(t, acc, filed):
    return {"ticker": t, "accession": acc, "filed": pd.Timestamp(filed), "items": "2.02", "severity": 0.0}


def test_dials_off_and_no_cap_by_default():
    D = CFG["driver_lab"]["daily"]
    assert D["enabled"] is False and D["cap_usd"] is None and D["max_filings"] > 0


def test_new_lists_only_recent_unlabelled(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", "old", "2026-11-01"), _r("ON", "new", "2026-12-10")])
    out = DY.new_filings(cfg_on(lookback_days=5), tmp_path, ["ON"], today="2026-12-11")
    assert list(out["accession"]) == ["new"]


def test_labelled_under_current_version_not_listed(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", "new", "2026-12-10")])
    monkeypatch.setattr(FA, "read_labels", lambda root, t: pd.DataFrame({"accession": ["new"], "prompt_id": [FA.prompt_id(CFG)]}))
    assert DY.new_filings(cfg_on(), tmp_path, ["ON"], today="2026-12-11").empty


def test_gate_refuses_without_cap_reason_confirm(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", "new", "2026-12-10")])
    ok, lines = DY.gate(cfg_on(cap_usd=None), tmp_path, ["ON"], reason=None, confirm=True, today="2026-12-11")
    assert not ok and any("cap" in l.lower() for l in lines) and any("reason" in l.lower() for l in lines)


def test_gate_dry_run_unless_confirm(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", "new", "2026-12-10")])
    ok, lines = DY.gate(cfg_on(cap_usd=1.0), tmp_path, ["ON"], reason="daily", confirm=False, today="2026-12-11")
    assert not ok and "DRY RUN" in lines[-1]
    ok, _ = DY.gate(cfg_on(cap_usd=1.0), tmp_path, ["ON"], reason="daily", confirm=True, today="2026-12-11")
    assert ok


def test_over_max_filings_refused_not_truncated(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", f"a{i}", "2026-12-10") for i in range(3)])
    ok, lines = DY.gate(cfg_on(cap_usd=100.0, max_filings=2), tmp_path, ["ON"], reason="d", confirm=True, today="2026-12-11")
    assert not ok and any("max_filings" in l for l in lines)


def test_one_run_per_day(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", "new", "2026-12-10")])
    d = tmp_path / "store" / "filings_ai"
    d.mkdir(parents=True)
    (d / "_runs.json").write_text(json.dumps({"runs": [{"at": "2026-12-11T14:00:00+00:00", "reason": "daily"}]}))
    ok, lines = DY.gate(cfg_on(cap_usd=1.0), tmp_path, ["ON"], reason="d", confirm=True, today="2026-12-11")
    assert not ok and any("already ran" in l for l in lines)
    ok, _ = DY.gate(cfg_on(cap_usd=1.0), tmp_path, ["ON"], reason="d", confirm=True, today="2026-12-12")
    assert ok


def test_wrong_reader_version_refused(monkeypatch, tmp_path):
    _cands(monkeypatch, [_r("ON", "new", "2026-12-10")])
    ok, lines = DY.gate(cfg_on(expect_prompt_id="other"), tmp_path, ["ON"], reason="d", confirm=True, today="2026-12-11")
    assert not ok and any("expected" in l for l in lines)
    ok, _ = DY.gate(cfg_on(expect_prompt_id=FA.prompt_id(CFG)), tmp_path, ["ON"], reason="d", confirm=True, today="2026-12-11")
    assert ok


def test_run_lock_exclusive_and_released(tmp_path):
    import pytest
    with DY.run_lock(tmp_path):
        with pytest.raises(DY.Busy):
            with DY.run_lock(tmp_path):
                pass
    with DY.run_lock(tmp_path):
        pass


def test_non_daily_run_does_not_use_up_the_day(tmp_path):
    d = tmp_path / "store" / "filings_ai"
    d.mkdir(parents=True)
    (d / "_runs.json").write_text(json.dumps({"runs": [{"at": "2026-12-11T20:00:00+00:00", "reason": "exam"}]}))
    assert not DY.ran_today(tmp_path, "2026-12-11")


def test_committed_config_refuses_the_daily_ai_run_zero_dollar_rule(tmp_path):
    """emci 2026-12-17: $0 Anthropic API. The committed daily cap is null, so the gate must refuse."""
    assert DY.settings(CFG).get("cap_usd") is None
    ok, lines = DY.gate(CFG, tmp_path, [], "daily test", True, today="2026-12-17")
    assert not ok
