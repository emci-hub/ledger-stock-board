"""Driver Lab Part 7 step 1: filing-text severity, 8-K earnings fallback, frozen windows, classifier, spillover,
empty desk tables. Offline fixtures only (no SEC calls)."""
import copy
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from crowd_data import drivers as DR, event_decay as ED, event_tables as ET, filing_text as FT
from crowd_data.config import load_config
from crowd_data.regimes import earnings_from_8k
from crowd_data.sources import sec_filings

CFG = load_config()
HERE = Path(__file__).resolve().parent.parent


def with_dials(**paths):
    cfg = copy.deepcopy(CFG)
    for path, val in paths.items():
        node = cfg
        keys = path.split("__")
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = val
    return cfg


def test_all_step1_dials_ship_off():
    D = CFG["driver_lab"]
    assert not D["filing_text"]["enabled"] and not D["filing_text"]["use_severity"]
    assert not D["earnings_fallback"]["enabled"] and not D["freeze"]["enabled"]
    assert not D["classifier"]["enabled"] and not D["classifier"]["spillover"]["enabled"]
    assert not D["event_tables"]["enabled"]


# ---- keyword severity ----
def test_score_largest_hit_wins_and_ties_go_negative():
    s = FT.score("The Company announced a share repurchase. Record revenue this quarter.", "8.01", CFG)
    assert s["severity"] == 2 and len(s["hits"]) == 2
    s = FT.score("Record revenue. The company also lowered guidance for next year.", "2.02", CFG)
    assert s["severity"] == -2                                     # +2 vs -2: tie goes negative
    s = FT.score("Nothing to see here.", "8.01", CFG)
    assert np.isnan(s["severity"]) and s["hits"] == []            # no hit = unknown, never 0


def test_ceo_exit_rule_needs_item_502_and_both_lists():
    txt = "Jane Doe, Chief Executive Officer, resigned effective immediately."
    assert FT.score(txt, "5.02", CFG)["severity"] == -2
    assert FT.score(txt, "5.02", CFG)["driver"] == "D4"
    assert np.isnan(FT.score(txt, "8.01", CFG)["severity"])        # item-limited rules don't fire on other items
    assert FT.score("The board appointed John Roe as director.", "5.02", CFG)["severity"] == 1


def test_whole_words_only():
    assert "restate" not in [h[0] for h in FT.score("restated aims", "8.01", CFG)["hits"]]
    assert FT.score("we will restate the 2023 statements", "4.02", CFG)["severity"] == -3


def test_strip_html_and_pick_docs():
    assert FT.strip_html("<p>Record&nbsp;revenue</p><script>x=1</script>") == "Record revenue"
    idx = {"directory": {"item": [
        {"name": "0001-23-000001.txt", "size": "900"}, {"name": "0001-23-000001-index.htm", "size": "100"},
        {"name": "d8k.htm", "size": "20000"}, {"name": "ex99-1.htm", "size": "50000"}, {"name": "R1.htm", "size": "10"},
        {"name": "ex10-1.htm", "size": "9000000"}, {"name": "logo.jpg", "size": "10"}]}}
    names, skipped = FT.pick_docs(idx, "0001-23-000001", CFG)
    assert names == ["d8k.htm", "ex99-1.htm"] and skipped == 1


def _store(tmp_path, t="ABC", cik=123):
    fil = pd.DataFrame({"ticker": t, "form": ["8-K", "8-K", "10-Q"], "filed": pd.to_datetime(["2021-03-01", "2021-05-03", "2021-05-05"]),
                        "accepted": pd.to_datetime(["2021-03-01T21:05:00Z", "2021-05-03T12:00:00Z", "2021-05-05T20:00:00Z"]),
                        "source": "sec_edgar", "items": ["5.02,9.01", "2.02,9.01", None], "cik": cik,
                        "accession": ["0000123-21-000001", "0000123-21-000002", "0000123-21-000003"],
                        "primary_doc": ["a.htm", "b.htm", "c.htm"]})
    (tmp_path / "store" / "filings").mkdir(parents=True)
    fil.to_parquet(tmp_path / "store" / "filings" / f"{t}.parquet", index=False)
    return fil


def test_run_scores_and_stores_hits_only_and_skips_done(tmp_path):
    _store(tmp_path)
    cfg = with_dials(driver_lab__filing_text__enabled=True)
    texts = {"a.htm": "<p>Our CEO resigned.</p>", "b.htm": "<p>Record revenue; raised guidance.</p>"}
    calls = []

    def gj(url):
        calls.append(url)
        acc = url.split("/")[-2]
        return {"directory": {"item": [{"name": "a.htm" if acc.endswith("1") else "b.htm", "size": "100"}]}}

    def gt(url):
        calls.append(url)
        return texts[url.rsplit("/", 1)[1]]

    out = FT.run(cfg, tmp_path, gj, gt, ["ABC"], log=lambda *_: None)
    assert out["results"]["ABC"]["new"] == 2
    s = FT.read_text_scores(tmp_path, "ABC").set_index("accession")
    assert s.loc["0000123-21-000001", "severity"] == -2 and s.loc["0000123-21-000002", "severity"] == 2
    assert "text" not in s.columns and s["url"].str.startswith("https://www.sec.gov/Archives/edgar/data/123/").all()
    n = len(calls)
    FT.run(cfg, tmp_path, gj, gt, ["ABC"], log=lambda *_: None)
    assert len(calls) == n                                         # already scored: no new requests


def test_sec_rows_keep_accession_and_missing_page_fails(tmp_path):
    sub = {"filings": {"recent": {"form": ["8-K"], "filingDate": ["2024-01-02"], "acceptanceDateTime": ["2024-01-02T21:00:00Z"],
                                  "accessionNumber": ["0000001-24-000001"], "primaryDocument": ["x.htm"], "items": ["8.01"]},
                       "files": [{"name": "CIK0000000001-submissions-001.json"}]}}
    with pytest.raises(RuntimeError, match="missing"):
        sec_filings.filings_frame(sub, "X", lambda u: None, "https://data.sec.gov/submissions/CIK0000000001.json", 1)
    df = sec_filings.filings_frame({"filings": {"recent": sub["filings"]["recent"]}}, "X", None, "u", 1)
    assert df.loc[0, "accession"] == "0000001-24-000001" and df.loc[0, "cik"] == 1
    assert sec_filings.filing_url(1, "0000001-24-000001") == "https://www.sec.gov/Archives/edgar/data/1/000000124000001/"


def test_text_severity_used_only_with_dial(tmp_path):
    fil = _store(tmp_path)
    days = pd.bdate_range("2021-02-01", "2021-06-30")
    txt = pd.DataFrame({"accession": ["0000123-21-000001"], "severity": [-2.0], "driver": ["D4"]})
    off = ED.events(days, None, None, fil, CFG, text=txt).set_index("type")
    on = ED.events(days, None, None, fil, with_dials(driver_lab__filing_text__use_severity=True), text=txt).set_index("type")
    assert off.loc["LEADER_CHANGE", "severity"] == 0 and on.loc["LEADER_CHANGE", "severity"] == -2
    assert on.loc["LEADER_CHANGE", "hint"] == "D4" and "edgar/data/123/" in on.loc["LEADER_CHANGE", "evidence"]


# ---- earnings fallback from 8-K 2.02 ----
def test_earnings_fallback_fills_gaps_never_guesses_timing():
    fil = pd.DataFrame({"form": ["8-K"] * 4, "filed": pd.to_datetime(["2021-01-26", "2021-04-27", "2021-07-27", "2021-10-26"]),
                        "accepted": pd.to_datetime(["2021-01-26T21:05:00Z", "2021-04-27T11:00:00Z",
                                                    "2021-07-27T17:00:00Z", "2021-10-26T21:01:00Z"]),
                        "items": ["2.02,9.01"] * 4, "cik": 789, "accession": ["a-1", "a-2", "a-3", "a-4"]})
    earn = pd.DataFrame({"report_date": pd.to_datetime(["2021-10-26"]), "when": ["after market close"], "surprise_pct": [3.0]})
    assert earnings_from_8k(fil, earn, CFG) is earn                # dial off: untouched
    out = earnings_from_8k(fil, earn, with_dials(driver_lab__earnings_fallback__enabled=True))
    got = out.set_index("report_date")
    assert len(out) == 3                                           # Oct = already stored; Jul = mid-session -> skipped
    assert got.loc["2021-01-26", "when"] == "after market close" and got.loc["2021-04-27", "when"] == "before market open"
    assert np.isnan(got.loc["2021-01-26", "surprise_pct"]) and got.loc["2021-10-26", "surprise_pct"] == 3.0


# ---- frozen windows ----
def test_frozen_windows_not_overwritten_without_refreeze(tmp_path):
    p = tmp_path / "w" / "windows.json"
    summ = pd.DataFrame({"type": ["EARNINGS"], "events": [40]})
    assert ED.save_frozen(p, ED.frozen_record({"EARNINGS": (-1, 3)}, summ, CFG, "2026-12-10 06:00 CST"), False).startswith("wrote")
    assert "kept" in ED.save_frozen(p, ED.frozen_record({"EARNINGS": (0, 9)}, summ, CFG, "later"), False)
    assert ED.load_frozen(p) == {"EARNINGS": (-1, 3)}
    ED.save_frozen(p, ED.frozen_record({"EARNINGS": (0, 9)}, summ, CFG, "later"), True)
    assert ED.load_frozen(p) == {"EARNINGS": (0, 9)} and len(list(p.parent.glob("windows_*.json"))) == 1
    assert json.loads(p.read_text())["measured_on"] == [CFG["driver_lab"]["freeze"]["measure_start"],
                                                        CFG["driver_lab"]["freeze"]["measure_end"]]


# ---- classifier ----
def test_classifier_drivers_scope_evidence_and_no_pre_day_for_unscheduled():
    days = pd.bdate_range("2023-01-02", periods=40)
    ev = pd.DataFrame([
        {"i": 10, "type": "EARNINGS", "date": days[10], "detail": "", "hint": None, "evidence": "earnings store"},
        {"i": 20, "type": "LEADER_CHANGE", "date": days[20], "detail": "", "hint": None, "evidence": "https://sec/x"},
        {"i": 30, "type": "CPI", "date": days[30], "detail": "", "hint": None, "evidence": "https://bls"},
        {"i": 34, "type": "COMPANY_NEWS", "date": days[34], "detail": "", "hint": "D6", "evidence": "https://sec/y"}])
    w = {"EARNINGS": (-1, 2), "LEADER_CHANGE": (-1, 5), "CPI": (0, 0), "COMPANY_NEWS": (-1, 1)}
    t = DR.tag_days(days, ev, w, CFG).set_index("date")
    assert t.loc[days[9], "drivers"] == "D1"                       # scheduled: the day before counts
    assert t.loc[days[19], "regime"] == "QUIET"                    # unscheduled 8-K: never before it was public
    assert t.loc[days[25], "drivers"] == "D4" and t.loc[days[25], "evidence"] == "https://sec/x"
    assert t.loc[days[26], "regime"] == "QUIET"
    assert t.loc[days[30], "scopes"] == "WORLD" and t.loc[days[30], "drivers"] == "D3"
    assert t.loc[days[34], "drivers"] == "D6" and t.loc[days[33], "regime"] == "QUIET"   # text hint wins


def test_classifier_unexplained_and_later_events_do_not_change_past_tags():
    days = pd.bdate_range("2023-01-02", periods=40)
    abn = np.ones(40)
    abn[5] = 6.0
    frame = pd.DataFrame({"date": days, "abn": abn})
    ev = pd.DataFrame([{"i": 20, "type": "LEADER_CHANGE", "date": days[20], "detail": "", "hint": None, "evidence": None}])
    t1, base = DR.classify(frame, ev, {}, CFG)
    assert bool(t1.loc[5, "unexplained"]) and base == pytest.approx(1.0, rel=0.2)
    later = pd.concat([ev, pd.DataFrame([{"i": 30, "type": "RESTATEMENT", "date": days[30], "detail": "", "hint": None,
                                          "evidence": None}])], ignore_index=True)
    t2 = DR.tag_days(days, later, {}, CFG)
    assert (t2.loc[:29, "regime"] == DR.tag_days(days, ev, {}, CFG).loc[:29, "regime"]).all()


# ---- spillover ----
def test_spillover_uses_only_correlation_before_day0():
    rng = np.random.default_rng(1)
    days = pd.bdate_range("2022-01-03", periods=300)
    base = rng.normal(0, 2, 300)
    rets = {"NVDA": pd.Series(base, index=days),
            "AMD": pd.Series(base * 0.9 + rng.normal(0, 0.5, 300), index=days),
            "XOM": pd.Series(rng.normal(0, 2, 300), index=days)}
    rets["XOM"].iloc[200:] = rets["NVDA"].iloc[200:]               # becomes correlated only AFTER day 0
    ev = pd.DataFrame([{"i": 200, "type": "LEADER_CHANGE", "date": days[200], "evidence": "https://sec/z"}])
    cfg = with_dials(driver_lab__classifier__spillover__enabled=True)
    pairs = DR.spillover({"NVDA": ev}, rets, cfg).set_index("ticker")
    assert bool(pairs.loc["AMD", "related"]) and not bool(pairs.loc["XOM", "related"])
    assert pairs.loc["AMD", "corr_to"] < days[200]
    se = DR.spill_events(pairs.reset_index(), "AMD", days)
    assert se.loc[0, "i"] == 200 and se.loc[0, "window_type"] == "LEADER_CHANGE"
    t = DR.tag_days(days, se, {"LEADER_CHANGE": (-1, 3)}, cfg).set_index("date")
    assert t.loc[days[201], "drivers"] == "SPILL" and t.loc[days[201], "scopes"] == "SECTOR"
    assert t.loc[days[199], "regime"] == "QUIET"
    eff = DR.spill_effect(pairs.reset_index(), {"AMD": rets["AMD"].abs(), "XOM": rets["XOM"].abs()})
    assert set(eff["related"]) == {True, False}


# ---- desk tables ----
def test_event_tables_empty_with_appendix_b_fields_and_never_overwritten(tmp_path):
    out = ET.write_empty(tmp_path)
    assert all("created" in x for x in out)
    f = pd.read_parquet(tmp_path / "store" / "driver_lab" / "events" / "fear_events.parquet")
    assert len(f) == 0 and {"item_502_filed", "product_flag", "outcome", "headline_url", "scope", "sources_json"} <= set(f.columns)
    assert all("kept" in x for x in ET.write_empty(tmp_path))


# ---- the CLI end to end on a tiny synthetic store ----
def test_cli_tag_end_to_end(tmp_path, monkeypatch):
    rng = np.random.default_rng(3)
    d = pd.bdate_range("2020-01-02", "2025-11-28")
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    (tmp_path / "store" / "earnings").mkdir(parents=True)
    common = rng.normal(0, 1, len(d))
    for t in ["SPY", "SMH", "NVDA", "AMD"]:
        r = common + rng.normal(0, 1 if t != "SPY" else 0.2, len(d))
        px = 100 * np.cumprod(1 + r / 100)
        pd.DataFrame({"date": d, "close": px, "adj_close": px}).to_parquet(tmp_path / "store" / "stocks" / f"{t}.parquet")
    for t in ["NVDA", "AMD"]:
        pd.DataFrame({"report_date": d[30::63], "when": "after market close", "surprise_pct": 5.0}).to_parquet(
            tmp_path / "store" / "earnings" / f"{t}.parquet")
    cfg = with_dials(data_root=str(tmp_path), driver_lab__classifier__enabled=True, driver_lab__freeze__enabled=True,
                     driver_lab__classifier__spillover__enabled=True, driver_lab__classifier__tickers=["NVDA", "AMD"])
    spec = importlib.util.spec_from_file_location("driver_lab_cli", HERE / "driver_lab.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(HERE))
    spec.loader.exec_module(mod)
    mod.cmd_tag(cfg, type("A", (), {"refreeze": False})())
    rep = (tmp_path / "reports" / "driver_tags.md").read_text(encoding="utf-8")
    assert "FROZEN on 2020-01-01..2022-12-31" in rep and "Period shown: 2023-01-01..2025-11-30" in rep
    tags = pd.read_parquet(tmp_path / "store" / "driver_lab" / "tags" / "NVDA.parquet")
    assert {"drivers", "scopes", "evidence", "unexplained"} <= set(tags.columns) and (tags["drivers"].str.contains("D1")).any()
    assert (tmp_path / "store" / "driver_lab" / "windows.json").exists()
