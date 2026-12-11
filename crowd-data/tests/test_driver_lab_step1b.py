"""Driver Lab step 1b: 10-K relationship map, POLICY events, context notes. Offline fixtures only."""
import copy

import numpy as np
import pandas as pd

from crowd_data import drivers as DR, event_tables as ET, policy as PO, relations as RL
from crowd_data.config import load_config

CFG = load_config()


def test_step1b_dials_ship_off():
    D = CFG["driver_lab"]
    assert not D["relations"]["enabled"] and not D["relations"]["use_in_spillover"]
    assert not D["policy"]["enabled"] and not D["policy"]["use_in_tags"]


def test_links_relation_word_share_and_self_skipped():
    txt = ("We compete with Advanced Micro Devices and Intel. Our products are manufactured by TSMC. "
           "Sales to Microsoft accounted for 19% of our total revenue in fiscal 2024. NVIDIA is our name.")
    got = {x["mentioned"]: x for x in RL.links(txt, "NVDA", CFG)}
    assert got["AMD"]["relation"] == "competitor" and got["MSFT"]["relation"] == "customer"
    assert got["MSFT"]["share_pct"] == 19.0 and np.isnan(got["AMD"]["share_pct"])
    assert "NVDA" not in got and "MU" not in got


def test_link_before_is_dated():
    rel = pd.DataFrame({"filer": ["AMD", "AMD"], "mentioned": ["NVDA", "NVDA"],
                        "filed": pd.to_datetime(["2022-02-01", "2023-02-01"]), "relation": ["mention", "competitor"],
                        "share_pct": [np.nan, np.nan], "url": ["u1", "u2"]})
    assert RL.link_before(rel, "NVDA", "AMD", "2021-06-01") is None
    assert RL.link_before(rel, "NVDA", "AMD", "2022-06-01")["relation"] == "mention"
    assert RL.link_before(rel, "NVDA", "AMD", "2023-02-01")["relation"] == "mention"   # same-day filing not yet known


def test_relations_run_stores_links_only(tmp_path):
    fil = pd.DataFrame({"ticker": "AMD", "form": ["10-K"], "filed": pd.to_datetime(["2023-02-27"]),
                        "accepted": pd.to_datetime(["2023-02-27T21:00:00Z"]), "source": "sec_edgar", "items": [None],
                        "cik": 2488, "accession": ["0000002488-23-000047"], "primary_doc": ["amd-20221231.htm"]})
    (tmp_path / "store" / "filings").mkdir(parents=True)
    fil.to_parquet(tmp_path / "store" / "filings" / "AMD.parquet", index=False)
    cfg = copy.deepcopy(CFG)
    calls = []

    def gt(url):
        calls.append(url)
        return "<p>Our main competitor is NVIDIA.</p>"
    RL.run(cfg, tmp_path, gt, ["AMD"], log=lambda *_: None)
    RL.run(cfg, tmp_path, gt, ["AMD"], log=lambda *_: None)
    rel = RL.read_relations(tmp_path)
    assert len(calls) == 1 and rel.iloc[0]["mentioned"] == "NVDA" and rel.iloc[0]["relation"] == "competitor"
    assert "text" not in rel.columns


def test_policy_classify_sign_never_guessed():
    c = PO.classify("Implementation of Additional Export Controls: Certain Advanced Computing Items", "", CFG)
    assert c["sign"] == -1 and "SEMIS" in c["sectors"] and c["scope"] == "SECTOR"
    c = PO.classify("Removing Barriers to American Leadership in Artificial Intelligence", "", CFG)
    assert c["sign"] == 1 and "AI_SOFTWARE" in c["sectors"]
    c = PO.classify("Rescinding restrictions on chips", "", CFG)
    assert np.isnan(c["sign"])                                         # both words: unknown, not guessed
    c = PO.classify("Regulating Imports With a Reciprocal Tariff", "", CFG)
    assert c["scope"] == "WORLD" and c["sign"] == -1


def test_policy_run_paginates_and_events_for_ticker(tmp_path):
    cfg = copy.deepcopy(CFG)
    cfg["driver_lab"]["policy"]["queries"] = cfg["driver_lab"]["policy"]["queries"][:1]
    cfg["driver_lab"]["policy"]["max_per_second"] = 1000
    pages = {None: {"results": [{"document_number": "2022-21658", "title": "Implementation of Additional Export Controls: "
                                 "Certain Advanced Computing and Semiconductor Manufacturing Items", "type": "Rule",
                                 "publication_date": "2022-10-13", "signing_date": None, "html_url": "https://fr/1"}],
                    "next_page_url": "p2"},
             "p2": {"results": [{"document_number": "2025-0001", "title": "Removing Barriers to American Leadership in "
                                 "Artificial Intelligence", "type": "Presidential Document", "subtype": "Executive Order",
                                 "publication_date": "2025-01-31", "signing_date": "2025-01-23", "html_url": "https://fr/2"}]}}

    def gj(url, params=None):
        return pages[None] if params is not None else pages[url]
    out = PO.run(cfg, tmp_path, gj, log=lambda *_: None)
    assert out["documents"] == 2
    pol = PO.read_policy(tmp_path)
    days = pd.bdate_range("2022-10-03", "2025-02-28")
    nv = PO.events_for("NVDA", days, pol, cfg)
    assert len(nv) == 2 and nv.iloc[0]["date"] == pd.Timestamp("2022-10-13")
    assert nv.iloc[1]["date"] == pd.Timestamp("2025-01-23")            # signing day (policy.signing_day_is_day0, run 2)
    assert PO.events_for("JPM", days, pol, cfg).empty                  # chip rules don't tag a bank
    t = DR.tag_days(days, nv, {}, cfg).set_index("date")
    assert t.loc[pd.Timestamp("2022-10-13"), "drivers"] == "POLICY" and t.loc[pd.Timestamp("2022-10-13"), "scopes"] == "SECTOR"


def test_spillover_carries_dated_link():
    rng = np.random.default_rng(2)
    days = pd.bdate_range("2022-01-03", periods=200)
    b = rng.normal(0, 2, 200)
    rets = {"NVDA": pd.Series(b, index=days), "AMD": pd.Series(b + rng.normal(0, 0.5, 200), index=days)}
    ev = pd.DataFrame([{"i": 150, "type": "LEADER_CHANGE", "date": days[150], "evidence": None}])
    rel = pd.DataFrame({"filer": ["AMD"], "mentioned": ["NVDA"], "filed": [days[10]], "relation": ["competitor"],
                        "share_pct": [np.nan], "url": ["u"]})
    p = DR.spillover({"NVDA": ev}, rets, CFG, rel)
    assert p.iloc[0]["link"] == "competitor"
    eff = DR.spill_effect(p, {"AMD": rets["AMD"].abs()}, by_link=True)
    assert "link" in eff and eff.iloc[0]["link"] == "competitor"


def test_context_notes_schema():
    cols = dict(ET.SCHEMAS["context_notes"])
    assert {"kind", "note", "label", "as_of", "source_url"} <= set(cols)


def test_mixed_event_frame_keeps_each_types_window():
    days = pd.bdate_range("2023-01-02", periods=30)
    ev = pd.concat([pd.DataFrame([{"i": 5, "type": "JOBS", "date": days[5], "detail": "", "hint": None, "evidence": None}]),
                    pd.DataFrame([{"i": 15, "type": "SPILLOVER", "date": days[15], "window_type": "LEADER_CHANGE",
                                   "detail": "x", "hint": None, "evidence": None}])], ignore_index=True)
    t = DR.tag_days(days, ev, {"JOBS": (0, 0), "LEADER_CHANGE": (0, 2)}, CFG)
    assert t.loc[6, "regime"] == "QUIET" and t.loc[17, "drivers"] == "SPILL" and t.loc[18, "regime"] == "QUIET"


def test_keyword_boilerplate_negation_and_items():
    from crowd_data import filing_text as FT
    credit = "Upon an event of default, including bankruptcy of the borrower, the lenders may accelerate."
    assert np.isnan(FT.score(credit, "1.01,2.03,9.01", CFG)["severity"])          # credit agreement boilerplate
    assert np.isnan(FT.score("Amended and Restated Bylaws adopted.", "5.03", CFG)["severity"])
    assert FT.score("The company filed a voluntary petition under chapter 11.", "1.03", CFG)["severity"] == -3
    assert np.isnan(FT.score("There is no recall of any product.", "8.01", CFG)["severity"])   # negation
    assert FT.score("The company announced a recall of its chips.", "8.01", CFG)["severity"] == -2


def test_wanted_and_run_handle_nothing_to_score(tmp_path):
    from crowd_data import filing_text as FT
    fil = pd.DataFrame({"ticker": "XOM", "form": ["10-Q"], "filed": pd.to_datetime(["2026-08-01"]), "accepted": [None],
                        "source": "sec_edgar", "items": [None], "cik": 1, "accession": ["a"], "primary_doc": ["x"]})
    (tmp_path / "store" / "filings").mkdir(parents=True)
    fil.to_parquet(tmp_path / "store" / "filings" / "XOM.parquet", index=False)
    out = FT.run(CFG, tmp_path, None, None, ["XOM"], log=lambda *_: None)
    assert out["results"]["XOM"]["new"] == 0


def test_predecessor_cik_merges_old_history(tmp_path):
    from crowd_data.sources import sec_filings
    cfg = copy.deepcopy(CFG)
    cfg["filings"]["predecessor_ciks"] = {"XOM": [34088]}
    new = {"filings": {"recent": {"form": ["8-K"], "filingDate": ["2026-08-01"], "acceptanceDateTime": ["2026-08-01T21:00:00Z"],
                                  "accessionNumber": ["n-1"], "primaryDocument": ["a.htm"], "items": ["8.01"]}}}
    old = {"filings": {"recent": {"form": ["8-K"], "filingDate": ["2019-08-01"], "acceptanceDateTime": ["2019-08-01T21:00:00Z"],
                                  "accessionNumber": ["o-1"], "primaryDocument": ["b.htm"], "items": ["5.02"]}}}
    pages = {cfg["filings"]["tickers_url"]: {"0": {"cik_str": 2115436, "ticker": "XOM"}},
             cfg["filings"]["submissions_url"].format(cik="0002115436"): new,
             cfg["filings"]["submissions_url"].format(cik="0000034088"): old}
    out = sec_filings.run(cfg, tmp_path, lambda u: pages.get(u), ["XOM"], log=lambda *_: None)
    f = sec_filings.read_filings(tmp_path, "XOM")
    assert len(f) == 2 and f.loc[0, "cik"] == 34088 and not out["results"]["XOM"]["short_history"]


def test_world_events_tag_by_sector():
    days = pd.bdate_range("2025-01-20", periods=10)
    nv = PO.world_events_for("NVDA", days, CFG)
    assert len(nv) == 1 and nv.loc[0, "date"] == pd.Timestamp("2025-01-27") and nv.loc[0, "evidence"].startswith("https://")
    assert PO.world_events_for("JPM", days, CFG).empty


def test_non_reliance_only_on_402_and_policy_signing_day():
    from crowd_data import filing_text as FT
    assert np.isnan(FT.score("The lenders confirm non-reliance on any statement.", "1.01,2.03", CFG)["severity"])
    assert FT.score("Non-reliance on previously issued financial statements.", "4.02", CFG)["severity"] == -3
    assert np.isnan(FT.score("We help clients fight fraud.", "7.01", CFG)["severity"])
    pol = pd.DataFrame({"doc": ["d"], "title": ["Amendment to Duties"], "type": ["Presidential Document"], "subtype": [None],
                        "publication_date": pd.to_datetime(["2025-03-11"]), "signing_date": pd.to_datetime(["2025-03-06"]),
                        "sectors": [None], "scope": ["WORLD"], "sign": [-1.0], "url": ["u"], "query": ["q"]})
    days = pd.bdate_range("2025-03-03", periods=10)
    ev = PO.events_for("XOM", days, pol, CFG)
    assert ev.loc[0, "date"] == pd.Timestamp("2025-03-06") and "not known at the open" in ev.loc[0, "detail"]
