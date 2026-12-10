"""8-K keyword rule set 2 (sample check 2026-12-10): proximity, same sentence, skipped contracts, blanked risk
paragraphs, cached text + re-score with no SEC calls, checkpoints, hand-check sheet. Offline fixtures only."""
import copy

import numpy as np
import pandas as pd

from crowd_data import filing_text as FT
from crowd_data.config import load_config

CFG = load_config()


def cfg_set(n, **extra):
    c = copy.deepcopy(CFG)
    S = c["driver_lab"]["filing_text"]
    S["rules_set"] = n
    S.update(extra)
    return c


V1, V2 = cfg_set(1), cfg_set(2)


def test_dials_ship_off_and_set1_id_is_the_registered_one():
    S = CFG["driver_lab"]["filing_text"]
    assert S["rules_set"] == 1 and S["cache_text"] is False
    assert FT.rules_id(CFG) == CFG["driver_lab"]["dip_test"]["rules_id"]     # E2's frozen rules never move
    assert FT.rules_id(V2) != FT.rules_id(V1)


def test_ceo_named_is_not_a_ceo_exit_but_a_real_exit_is():
    said = [("d.htm", "Matt Murphy, president and CEO, said results were strong. A director announced his resignation.")]
    assert FT.score(said, "5.02,9.01", V1)["severity"] == -2                # the sample's false alarm (set 1)
    assert FT.score(said, "5.02,9.01", V2)["severity"] == -1                # set 2: only the director's exit
    real = [("d.htm", "John Smith, our Chief Executive Officer, informed the Board that he will resign effective March 1.")]
    assert FT.score(real, "5.02", V2)["severity"] == -2
    ratio = [("d.htm", "Proposal 3: CEO pay ratio. The resignation policy applies to directors.")]
    assert FT.score(ratio, "5.02", V2)["severity"] != -2


def test_for_cause_fraud_in_contract_is_ignored_real_allegation_hits():
    pay = [("ex10-1.htm", "Cause means any claims for fraud, misrepresentation or criminal charges"), ("d.htm", "Item 5.02")]
    assert FT.score(pay, "5.02", V1)["severity"] == -3
    assert np.isnan(FT.score(pay, "5.02", V2)["severity"])
    sec = [("pr.htm", "The SEC filed a complaint alleging securities fraud against the Company today.")]
    assert FT.score(sec, "8.01", V2)["severity"] == -3


def test_risk_paragraph_blanked_but_real_export_news_hits():
    risk = [("pr.htm", "This release contains forward-looking statements including risks from export controls, tariffs.")]
    assert FT.score(risk, "8.01", V1)["severity"] == -2
    assert np.isnan(FT.score(risk, "8.01", V2)["severity"])
    news = [("pr.htm", "The U.S. government informed the Company of a new license requirement under export controls.")]
    assert FT.score(news, "8.01", V2)["severity"] == -2


def test_auditor_dismissal_is_minus_one_in_set2():
    d = [("d.htm", "The Audit Committee dismissed KPMG LLP as the independent registered public accounting firm.")]
    assert FT.score(d, "4.01", V1)["severity"] == -3 and FT.score(d, "4.01", V2)["severity"] == -1


def _store(tmp_path, n=3):
    fil = pd.DataFrame({"ticker": "ABC", "form": "8-K", "filed": pd.date_range("2021-03-01", periods=n, freq="7D"),
                        "accepted": pd.date_range("2021-03-01T21:00Z", periods=n, freq="7D"), "source": "sec_edgar",
                        "items": "5.02,9.01", "cik": 123, "accession": [f"0000123-21-00000{i}" for i in range(n)],
                        "primary_doc": "a.htm"})
    (tmp_path / "store" / "filings").mkdir(parents=True)
    fil.to_parquet(tmp_path / "store" / "filings" / "ABC.parquet", index=False)


def _http(calls, text="<p>Matt Murphy, president and CEO, said hello. A director announced his resignation.</p>"):
    def gj(url):
        calls.append(url)
        return {"directory": {"item": [{"name": "a.htm", "size": "100"}]}}

    def gt(url):
        calls.append(url)
        return text
    return gj, gt


def test_cache_lets_a_rules_change_rescore_with_no_sec_calls(tmp_path):
    _store(tmp_path)
    calls = []
    gj, gt = _http(calls)
    c1 = cfg_set(1, enabled=True, cache_text=True)
    FT.run(c1, tmp_path, gj, gt, ["ABC"], log=lambda *_: None)
    assert (FT.read_text_scores(tmp_path, "ABC")["severity"] == -2).all()
    n = len(calls)
    c2 = cfg_set(2, enabled=True, cache_text=True)
    out = FT.run(c2, tmp_path, gj, gt, ["ABC"], log=lambda *_: None, cache_only=True)
    assert len(calls) == n and out["results"]["ABC"]["new"] == 3            # re-scored from disk only
    s = FT.read_text_scores(tmp_path, "ABC")
    assert (s["rules_id"] == FT.rules_id(c2)).all() and (s["severity"] == -1).all()
    assert not list(tmp_path.rglob("*.parquet.tmp"))


def test_cache_only_never_fetches_and_reports_missing(tmp_path):
    _store(tmp_path)
    calls = []
    gj, gt = _http(calls)
    out = FT.run(cfg_set(2, enabled=True), tmp_path, gj, gt, ["ABC"], log=lambda *_: None, cache_only=True)
    assert calls == [] and out["results"]["ABC"]["no_cache"] == 3 and out["results"]["ABC"]["new"] == 0


def test_checkpoint_keeps_finished_filings_after_a_stop(tmp_path):
    _store(tmp_path, n=4)
    calls = []
    gj, gt0 = _http(calls)

    def gt(url):
        if len([c for c in calls if c.endswith("a.htm")]) >= 3:
            raise KeyboardInterrupt                                         # the person stops the run
        return gt0(url)
    try:
        FT.run(cfg_set(1, enabled=True, save_every=2), tmp_path, gj, gt, ["ABC"], log=lambda *_: None)
    except KeyboardInterrupt:
        pass
    assert len(FT.read_text_scores(tmp_path, "ABC")) == 2                  # first checkpoint survived


def test_hand_check_sheet_shows_text_around_hit(tmp_path):
    _store(tmp_path)
    calls = []
    gj, gt = _http(calls)
    c1 = cfg_set(1, enabled=True, cache_text=True)
    FT.run(c1, tmp_path, gj, gt, ["ABC"], log=lambda *_: None)
    rows = FT.examples(c1, tmp_path, ["ABC"], per_bucket=2)
    assert len(rows) == 2 and all(r["bucket"] == -2 and "ceo" in r["evidence"] for r in rows)
    assert set(rows[0]) == {"bucket", "ticker", "filed", "items", "hits", "evidence", "url"}   # no prices, no returns


V3 = cfg_set(3)


def test_set3_risk_list_before_marker_and_merger_terms_do_not_hit():
    risk = [("pr", "Risks include circumstances that could give rise to the termination of the merger agreement. "
                   "The foregoing list of factors is not exhaustive.")]
    assert np.isnan(FT.score(risk, "8.01", V3)["severity"])
    real = [("pr", "Both parties have mutually agreed to terminate the merger agreement.")]
    assert FT.score(real, "1.02", V3)["severity"] == -2
    assert FT.rules_id(V3) not in (FT.rules_id(V1), FT.rules_id(V2))


def test_set3_ceo_leaving_to_be_ceo_elsewhere_or_planned_succession_is_not_minus2():
    away = [("d", "Mr. X will resign from his position effective May 2 to become the chief executive officer of another company.")]
    plan = [("d", "As part of a planned succession, our Chief Executive Officer will step down and be succeeded by the President.")]
    fired = [("d", "The Board terminated John Smith as Chief Executive Officer effective immediately.")]
    assert FT.score(away, "5.02", V3)["severity"] == -1 and FT.score(plan, "5.02", V3)["severity"] != -2
    assert FT.score(fired, "5.02", V3)["severity"] == -2


def test_set3_repeated_export_line_counts_once_then_drops():
    rows = []
    for i, d in enumerate(["2020-05-28", "2020-08-27", "2021-06-01"]):
        sc = FT.score([("pr", "The Company was informed of new export restrictions on shipments to certain customers.")], "8.01", V3)
        rows.append({"ticker": "ABC", "filed": pd.Timestamp(d), "severity": sc["severity"], "driver": sc["driver"],
                     "hits": "x", "rule_hits": __import__("json").dumps(sc["rule_hits"])})
    out = FT.first_only(pd.DataFrame(rows), V3)
    # first hit kept; 91 days later = repeat (dropped); 278 days after that = new again
    assert out["severity"].tolist()[0] == -2 and np.isnan(out["severity"].tolist()[1]) and out["severity"].tolist()[2] == -2
    assert FT.first_only(out, V3)["severity"].equals(out["severity"])          # idempotent
