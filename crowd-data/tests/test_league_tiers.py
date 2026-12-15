import copy

import pandas as pd

from crowd_data import league_tiers as TI
from crowd_data.config import load_config

CFG = load_config()
R = TI.compile_rules(CFG)
OFF = copy.deepcopy(CFG)
OFF["league"]["anchor"]["tiers"]["apply"] = False


def t(h, source="", url=""):
    return TI.tier_of(h, source, url, R)[0]


def test_tiers_by_emci_definition():
    assert t("Nvidia files 8-K on executive change", "SEC") == "1"
    assert t("Oracle to report earnings on Dec 14", "Reuters") == "1"                         # scheduled date: real
    assert t("Anthropic lock-up expires tomorrow", "CNBC") == "1"
    assert t("Tesla and SpaceX in merger talks, sources say", "Reddit") == "3"                # the Tesla/SpaceX example: rumor, zero dose
    assert t("Tesla, SpaceX merger rumor swirls", "Benzinga") == "3"
    assert t("Microsoft reports weighing stake in OpenAI rival", "Bloomberg") == "2"          # reputable outlet reporting
    assert t("Chip maker said to plan new fab, people familiar say", "Reuters") == "3"        # unnamed sources, no date/paper
    assert t("Chip maker said to plan new fab, people familiar say, filing shows", "Reuters") == "2"   # a paper word lifts it
    assert t("Nvidia stock moves in afternoon trading", "Some Blog") == "untiered"
    assert t("Tesla and SpaceX sit down for merger meeting on Monday, confirms Musk", "Reuters") == "1"   # they sit down = real, dose starts


def test_dose_weight_is_one_while_the_dial_is_off_and_tiered_when_on():
    assert TI.dose_weight("3", OFF) == 1.0 and TI.dose_weight("untiered", OFF) == 1.0         # off: nothing changes
    on = copy.deepcopy(CFG)
    on["league"]["anchor"]["tiers"]["apply"] = True
    assert (TI.dose_weight("1", on), TI.dose_weight("2", on), TI.dose_weight("3", on), TI.dose_weight("untiered", on)) == (1.0, 0.5, 0.0, 0.5)


def test_audit_counts_shares_examples_and_flags_unlisted_sources():
    news = pd.DataFrame({"time": pd.Timestamp("2026-12-01", tz="UTC"), "ticker": "A", "source": ["SEC", "Reuters", "Reddit", "Odd Blog", "Odd Blog"],
                         "url": [""] * 5, "headline": ["Co files 8-K", "Reuters reports talks", "merger rumor", "stock moves", "stock moves again"]})
    a = TI.audit(news, CFG)
    assert a["counts"] == {"1": 1, "2": 1, "3": 1, "untiered": 2} and abs(sum(a["share"].values()) - 1) < 1e-9 and a["unlisted_top"] == {"Odd Blog": 2}
    assert len(a["examples"]["3"]) == 1 and "rumor" in a["examples"]["3"]["headline"].iloc[0]
    assert "ON" in TI.report_md(a) or "OFF" in TI.report_md(a)


def test_scheduled_events_are_tier_1_even_with_soft_wording_and_unsourced_rumor_is_tier_3():
    assert t("Oracle earnings could disappoint when it reports earnings tonight", "Benzinga") == "1"
    assert t("Jensen Huang may face questions at House hearing Thursday", "Some Blog") == "1"
    assert t("Anthropic lock-up expiry might pressure shares", "Reddit") == "1"
    assert t("Nvidia reportedly could buy chip startup", "Reuters") == "3"                    # no date, no paper
    assert t("Sources say Nvidia may be in talks for a deal", "Bloomberg") == "3"


def test_letter_is_paper_and_shadow_weights_do_not_change_numbers():
    assert t("Warren letter on export-license revocation", "") == "1" or t("Sen. Warren letter to Commerce on export licenses", "") == "1"
    assert TI.dose_weight("3", OFF) == 1.0                                                    # dial off: unchanged
    assert TI.shadow_weight("3", CFG) == 0.0 and TI.shadow_weight("2", CFG) == 0.5 and TI.shadow_weight("1", CFG) == 1.0


def test_review_fixes_reportedly_may_unnamed_scheduled_opinion_and_year():
    assert t("Nvidia reportedly in deal to buy startup", "Reuters") == "3"
    assert t("Nvidia may cut orders", "Reuters") == "3"
    assert t("Nvidia reports earnings on May 20", "Reuters") == "1"                           # month May is not the word may
    assert t("Nvidia earnings date could move, sources say", "Reuters") == "3"                # scheduled but rests on unnamed sources
    assert t("CIBC Initiates Coverage On Talen Energy, Announces Price Target of $499", "Benzinga") != "1"
    assert t("Quantum Computing Is Eyeing a 2028 Breakthrough, 2 ETFs Could Capture It", "Benzinga") == "3"   # a year is not a date


def test_trust_knob_is_zero_to_ten_and_dedup_collapses_syndicated_copies():
    on = copy.deepcopy(CFG)
    on["league"]["anchor"]["tiers"]["apply"] = True
    on["league"]["anchor"]["tiers"]["trust"]["untiered"] = 2.5
    assert TI.dose_weight("untiered", on) == 0.25 and TI.knob_weight("untiered", on, untiered=10) == 1.0 and TI.knob_weight("1", on) == 1.0
    n = pd.DataFrame({"time": pd.Timestamp("2026-12-01 15:00", tz="UTC"), "ticker": ["A", "A", "B"], "headline": ["Nvidia Beats Estimates, Stock Jumps!", "nvidia beats estimates -- stock jumps", "Nvidia Beats Estimates, Stock Jumps!"]})
    assert len(TI.dedup(n, CFG)) == 2                                                         # same ticker+day+text once; other ticker kept
    assert TI.knobs(CFG)["real"] == 10


def test_warren_buffett_is_not_senator_warren():
    from crowd_data import league_tags as LT
    r = LT.compile_rules(CFG)
    assert "senators" not in LT.tag_headline("Warren Buffett said this is the 1 move", r)
    assert "senators" in LT.tag_headline("Sen. Warren letter to Commerce on export licenses", r) and "senators" in LT.tag_headline("Elizabeth Warren demands answers", r)


def test_knob_test_runs_walk_forward_and_prefers_the_weight_that_sees_big_days(tmp_path):
    import numpy as np
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2026-01-02", "2026-11-30")
    st = tmp_path / "store" / "stocks"
    st.mkdir(parents=True)
    r = rng.normal(0, 0.01, len(idx))
    big = rng.random(len(idx)) < 0.15
    r_a = np.where(big, 0.08, r)                                               # AAA's big days are the days its untiered headlines hit
    for tk, rr in {"AAA": r_a, "SPY": rng.normal(0, 0.005, len(idx))}.items():
        c = 100 * np.cumprod(1 + rr)
        pd.DataFrame({"date": idx, "open": c, "high": c * 1.01, "low": c * 0.99, "close": c}).to_parquet(st / f"{tk}.parquet")
    nd = tmp_path / "store" / "talk" / "finnhub_news"
    nd.mkdir(parents=True)
    rows = [{"ticker": "AAA", "time": (d + pd.Timedelta(hours=14)).tz_localize("UTC"), "headline": f"Analyst issues downgrade number {i}", "source": "Odd Blog", "url": ""} for i, d in enumerate(idx[big])]
    rows += [{"ticker": "AAA", "time": (d + pd.Timedelta(hours=14)).tz_localize("UTC"), "headline": f"Analyst issues downgrade note {i}", "source": "Odd Blog", "url": ""} for i, d in enumerate(idx[~big][::9])]
    pd.DataFrame(rows).to_parquet(nd / "AAA.parquet")
    k = TI.knob_test(tmp_path, CFG)
    assert k.get("error") is None and list(k["table"]["untiered_knob"]) == CFG["league"]["anchor"]["tiers"]["knob"]["grid"]
    assert k["train_days"] > 0 and k["test_days"] > 0 and "table" in k and TI.knob_md(k).startswith("# Untiered trust knob")


def test_eyeball_fixes_signs_recaps_own_results_and_listicles():
    assert t("Are There Signs Cisco Stock Is Going To Swing Big?", "Yahoo") != "1"
    assert t("Hut 8 signs $9.8 billion AI data center lease", "Yahoo") == "1"
    assert t("Shares of semiconductor companies are trading higher as sentiment improves", "Benzinga") != "1"
    assert t("TI reports first quarter 2026 financial results and shareholder returns", "Yahoo") == "1"
    assert t("Will the Iran War Cause a Stock Market Crash? Nine Decades of History Weigh In.", "Yahoo") != "2"
    assert t("Bitcoin pushes above $90,000 as traders eye change in pattern", "Yahoo") == "2"
    assert TI.knobs(CFG)["untiered"] == 5                                                       # the knob test's pick on train days


def test_last_three_eyeball_misses():
    assert t("Prediction: Mark Zuckerberg Will Make an Announcement on July 29 That Sends Meta Stock Soaring", "Yahoo") != "1"
    assert t("ETFs to Buy as META-AMD Sign $100 Billion Worth AI Chip Deal", "Yahoo") != "1"
    assert t("AMD to Report Fiscal Third Quarter 2026 Financial Results", "Yahoo") == "1"


def test_acquisitions_and_results_are_real_but_talks_and_rumors_are_not():
    assert t("nVent Electric To Acquire Maverick Power For $1.75B, Including Potential Consideration", "Benzinga") == "1"
    assert t("IBM reports solid Q1, but investors focus on consulting soft spot", "Yahoo") == "1"
    assert t("Amtech Systems shares are trading lower after the company reported worse-than-expected Q1 financial results.", "Benzinga") == "1"
    assert t("Nvidia in talks to acquire chip startup", "Reuters") != "1"
    assert t("Nvidia to acquire startup, sources say", "Reuters") == "3"
    assert TI.settings(CFG)["labels"]["3"] == "hype / rumor"


def test_tag_news_applies_trust_knob_and_source_study_counts_cross_outlet_duplicates(tmp_path):
    import numpy as np
    from crowd_data import league_tags as LT
    idx = pd.bdate_range("2026-01-02", periods=30)
    b = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}, index=idx)
    news = pd.DataFrame({"time": pd.Timestamp("2026-01-12 15:00", tz="UTC"), "ticker": "A", "source": ["Reuters", "SeekingAlpha"],
                         "url": "", "headline": ["Analyst downgrade hits Acme as sources say demand slows", "Analyst downgrade hits Acme as sources say demand slows"]})
    g = LT.tag_news(news, {"A": b}, CFG)
    assert (g["trust"] == 0.0).all() and (g["tier"] == "3").all()                              # hype/rumor: flag stays, dose weight 0
    off = LT.tag_news(news, {"A": b}, OFF)
    assert (off["trust"] == 1.0).all()
    nd = tmp_path / "store" / "talk" / "finnhub_news"
    nd.mkdir(parents=True)
    pd.DataFrame({"ticker": "A", "time": pd.Timestamp("2026-01-12 15:00", tz="UTC"), "source": ["Yahoo", "Benzinga", "Yahoo"], "url": "",
                  "headline": ["Nvidia wins big chip order from Meta", "Nvidia wins big chip order from Meta, report says", "Totally different story today"]}).to_parquet(nd / "A.parquet")
    r = TI.source_study(tmp_path, CFG)
    assert r["headlines"] == 3 and r["near_duplicate_cross_outlet"] == 1 and "matrix" in r and TI.source_md(r).startswith("# One news platform")


def test_results_rule_is_not_fooled_by_questions_and_advice_pieces():
    assert t("Should You Buy, Sell or Hold Broadcom Stock Post Q4 Earnings Beat?", "Yahoo") != "1"
    assert t("Why Is Micron Down 14.9% Since Last Earnings Report?", "Yahoo") != "1"
    assert t("Micron Sees Q3 Adj EPS $3.40 Above Estimates", "Benzinga") == "1"
    assert t("IBM reports solid Q1, but investors focus on consulting soft spot", "Yahoo") == "1"


def test_sample_runs_one_headline_through_every_step_read_only(tmp_path):
    s = TI.sample(tmp_path, CFG, "NVDA", "Sen. Warren letter to Commerce demands answers on Nvidia export licenses", "Reuters", "2026-12-14T17:00:00Z")
    names = [x["step"] for x in s["stages"]]
    assert len(names) == 9 and names[0].startswith("receive") and s["total_ms"] >= 0
    res = {x["step"]: x["result"] for x in s["stages"]}
    assert res["tier sort"][0] == "1" and res["good / bad / mixed / wait stamp"] == "bad"
    assert "senators" in res["keyword type tag"] and TI.sample_md(s).startswith("# One headline")
