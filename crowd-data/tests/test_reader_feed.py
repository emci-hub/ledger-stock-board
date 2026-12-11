"""Reader feed: CONFIRMED rows pass as a trusted input, WATCH only with its soft-list label, dial off by default."""
import copy

import pandas as pd

from crowd_data import reader_feed as RF
from crowd_data.config import load_config

CFG = load_config()
from crowd_data import filing_ai as FA
PID = FA.prompt_id(CFG)


def cfg_on(**kw):
    c = copy.deepcopy(CFG)
    c["driver_lab"]["reader_feed"]["enabled"] = True
    c["driver_lab"]["reader_feed"].update(kw)
    return c


def _write(root, ticker, rows):
    d = root / "store" / "filings_ai"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(d / f"{ticker}.parquet", index=False)


def _row(t, acc, tier, grade=8):
    return {"ticker": t, "accession": acc, "filed": pd.Timestamp("2026-03-02"), "items": "2.06", "category": "CHARGE",
            "grade": grade, "cascade_tier": tier, "quote": "q", "reason": "r", "prompt_id": PID, "model": "m"}


def test_dial_off_by_default():
    assert CFG["driver_lab"]["reader_feed"]["enabled"] is False
    assert CFG["driver_lab"]["reader_feed"]["include_watch"] is True


def test_confirmed_trusted_watch_soft_clean_dropped(tmp_path):
    _write(tmp_path, "ON", [_row("ON", "a1", "confirmed"), _row("ON", "a2", "watch", 5), _row("ON", "a3", "clean", 1)])
    out = RF.build(cfg_on(), tmp_path)
    assert set(out["accession"]) == {"a1", "a2"}
    a = out.set_index("accession")
    assert a.loc["a1", "label"] == RF.CONFIRMED_LABEL and a.loc["a2", "label"] == RF.WATCH_LABEL
    assert "not graded" in RF.WATCH_LABEL


def test_watch_can_be_switched_off(tmp_path):
    _write(tmp_path, "ON", [_row("ON", "a1", "confirmed"), _row("ON", "a2", "watch", 5)])
    out = RF.build(cfg_on(include_watch=False), tmp_path)
    assert list(out["accession"]) == ["a1"]


def test_missing_tier_never_defaults_to_confirmed(tmp_path):
    r = _row("ON", "a1", None)
    _write(tmp_path, "ON", [r, _row("ON", "a2", "unreviewed")])
    assert RF.build(cfg_on(), tmp_path).empty


def test_no_labels_gives_empty_with_schema(tmp_path):
    out = RF.build(cfg_on(), tmp_path)
    assert out.empty and list(out.columns) == RF.COLS


def test_off_dial_writes_nothing(tmp_path):
    _write(tmp_path, "ON", [_row("ON", "a1", "confirmed")])
    assert RF.write(CFG, tmp_path) is None
    assert not (tmp_path / "store" / "driver_lab" / "events" / "filing_reader_feed.parquet").exists()


def test_write_is_idempotent_and_never_reads_filings(tmp_path):
    _write(tmp_path, "ON", [_row("ON", "a1", "confirmed")])
    p = RF.write(cfg_on(), tmp_path)
    assert len(pd.read_parquet(p)) == 1
    RF.write(cfg_on(), tmp_path)
    assert len(pd.read_parquet(p)) == 1


def test_older_tiered_rows_join_labelled_and_current_wins(tmp_path):
    cur = _row("ON", "a1", "confirmed")
    old_same = {**_row("ON", "a1", "watch", 5), "prompt_id": "old"}
    old_only = {**_row("ON", "a9", "watch", 5), "prompt_id": "old"}
    no_tier = {**_row("ON", "a8", None), "prompt_id": "older"}
    _write(tmp_path, "ON", [cur, old_same, old_only, no_tier])
    out = RF.build(cfg_on(), tmp_path).set_index("accession")
    assert set(out.index) == {"a1", "a9"} and out.loc["a1", "tier"] == "confirmed" and bool(out.loc["a1", "current_version"])
    assert "older reader version" in out.loc["a9", "label"]
    assert list(RF.build(cfg_on(include_older_versions=False), tmp_path)["accession"]) == ["a1"]
