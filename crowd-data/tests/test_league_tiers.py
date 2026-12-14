import copy

import pandas as pd

from crowd_data import league_tiers as TI
from crowd_data.config import load_config

CFG = load_config()
R = TI.compile_rules(CFG)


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
    assert TI.dose_weight("3", CFG) == 1.0 and TI.dose_weight("untiered", CFG) == 1.0         # off: nothing changes
    on = copy.deepcopy(CFG)
    on["league"]["anchor"]["tiers"]["apply"] = True
    assert (TI.dose_weight("1", on), TI.dose_weight("2", on), TI.dose_weight("3", on), TI.dose_weight("untiered", on)) == (1.0, 0.5, 0.0, 0.0)


def test_audit_counts_shares_examples_and_flags_unlisted_sources():
    news = pd.DataFrame({"time": pd.Timestamp("2026-12-01", tz="UTC"), "ticker": "A", "source": ["SEC", "Reuters", "Reddit", "Odd Blog", "Odd Blog"],
                         "url": [""] * 5, "headline": ["Co files 8-K", "Reuters reports talks", "merger rumor", "stock moves", "stock moves again"]})
    a = TI.audit(news, CFG)
    assert a["counts"] == {"1": 1, "2": 1, "3": 1, "untiered": 2} and abs(sum(a["share"].values()) - 1) < 1e-9 and a["unlisted_top"] == {"Odd Blog": 2}
    assert len(a["examples"]["3"]) == 1 and "rumor" in a["examples"]["3"]["headline"].iloc[0]
    assert "OFF" in TI.report_md(a)


def test_scheduled_events_are_tier_1_even_with_soft_wording_and_unsourced_rumor_is_tier_3():
    assert t("Oracle earnings could disappoint when it reports earnings tonight", "Benzinga") == "1"
    assert t("Jensen Huang may face questions at House hearing Thursday", "Some Blog") == "1"
    assert t("Anthropic lock-up expiry might pressure shares", "Reddit") == "1"
    assert t("Nvidia reportedly could buy chip startup", "Reuters") == "3"                    # no date, no paper
    assert t("Sources say Nvidia may be in talks for a deal", "Bloomberg") == "3"


def test_letter_is_paper_and_shadow_weights_do_not_change_numbers():
    assert t("Warren letter on export-license revocation", "") == "1" or t("Sen. Warren letter to Commerce on export licenses", "") == "1"
    assert TI.dose_weight("3", CFG) == 1.0                                                    # dial off: unchanged
    assert TI.shadow_weight("3", CFG) == 0.0 and TI.shadow_weight("2", CFG) == 0.5 and TI.shadow_weight("1", CFG) == 1.0


def test_review_fixes_reportedly_may_unnamed_scheduled_opinion_and_year():
    assert t("Nvidia reportedly in deal to buy startup", "Reuters") == "3"
    assert t("Nvidia may cut orders", "Reuters") == "3"
    assert t("Nvidia reports earnings on May 20", "Reuters") == "1"                           # month May is not the word may
    assert t("Nvidia earnings date could move, sources say", "Reuters") == "3"                # scheduled but rests on unnamed sources
    assert t("CIBC Initiates Coverage On Talen Energy, Announces Price Target of $499", "Benzinga") != "1"
    assert t("Quantum Computing Is Eyeing a 2028 Breakthrough, 2 ETFs Could Capture It", "Benzinga") == "3"   # a year is not a date
