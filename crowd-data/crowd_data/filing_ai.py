"""8-K text -> AI bad-news label (Claude Haiku), replacing keyword severity as the E2 event label once it passes
the hand check. Driver Lab, dial driver_lab.filing_ai.enabled (default off).

Why: three rounds of keyword rules (2026-12-10) left 34% real at -2/-3: each fix exposed new boilerplate (bankruptcy
plans, bylaws, earnings-release footnotes about old events, "as you will recall", director bios). Reading for
"is this NEW, material bad news for the company?" is a language task, so one model reads the cached filing text
(filing_text cache_text) and returns a fixed-schema label. Labels come from TEXT only; the model is told not to use
what it knows happened later, and a leakage audit (agreement before vs after the model's training cutoff) is
required before any test uses these labels. Impact size is never asked: it is measured from prices later.
Stored in store/filings_ai/<TICKER>.parquet, keyed by accession + prompt_id (a prompt change = relabel, never silent).
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import filing_text as FT
from .sources.sec_filings import read_filings

COLS = ["ticker", "accession", "filed", "items", "new_info", "category", "tone", "severity", "successor_named",
        "successor_type", "quote", "reason", "confidence", "material_negatives", "bad_severity", "stage1_severity", "prefilter", "critic_verdict",
        "veto_reason", "evidence_quote", "evidence_ok", "critic_conf", "tier", "grade", "cascade_tier", "chars_sent", "in_tokens", "out_tokens", "model", "prompt_id", "labelled_at"]
TONES = ["clear_bad", "mild_bad", "neutral_or_routine", "good", "mixed"]


def settings(cfg: dict) -> dict:
    return (cfg.get("driver_lab") or {}).get("filing_ai") or {}


def negatives_on(cfg: dict) -> bool:
    return bool((settings(cfg).get("negatives_list") or {}).get("enabled"))


def two_stage_on(cfg: dict) -> bool:
    return bool((settings(cfg).get("two_stage") or {}).get("enabled"))


def layers_on(cfg: dict) -> bool:
    return bool((settings(cfg).get("layers") or {}).get("enabled"))


def redact_on(cfg: dict) -> bool:
    """Anchor calibration (emci 15:17Z 2026-12-11): blank company name, ticker and dates so the reader judges the text,
    not a remembered outcome. Applied to EVERY filing in the run (anchors and blind days alike)."""
    return bool((settings(cfg).get("redact") or {}).get("enabled"))


_NAME_RX = re.compile(r"\(?\s*exact name of (?:the )?registrant", re.I)
_SUFFIX = {"inc", "inc.", "incorporated", "corp", "corp.", "corporation", "co", "co.", "company", "ltd", "ltd.",
           "limited", "plc", "holdings", "holding", "group", "the", "n.v.", "s.a.", "llc", "l.p.", "lp", "&"}
_MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|" \
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_DATE_RXS = [re.compile(_MONTHS + r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s+(?:19|20)\d{2}", re.I),
             re.compile(_MONTHS + r"\s+(?:19|20)\d{2}", re.I),
             re.compile(r"\b\d{1,2}/\d{1,2}/(?:19|20)?\d{2}\b"),
             re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b")]
_YEAR_RX = re.compile(r"\b(?:19|20)\d{2}\b")
_COMPACT_DATE_RX = re.compile(r"(?<!\d)(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?!\d)")
_DOC_LABEL_RX = re.compile(r"\[[^\]\n]{1,100}\.(?:htm|html|txt|xml|xsd|pdf)\]", re.I)
_FILE_RX = re.compile(r"\b[a-z][a-z0-9]{0,9}[-_](?:19|20)\d{6}[a-z0-9_.\-]*", re.I)     # mdb-20240530.htm, ex99-1
_XBRL_RX = re.compile(r"(?<![\w\-])(?!us-gaap\b|dei\b|srt\b|xbrli\b|ifrs-full\b|country\b|iso4217\b)"
                      r"[a-z][a-z0-9\-]{1,9}(?=:[A-Z][A-Za-z]{2,})")                      # disca:SeniorNotes
_EMAIL_RX = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_URL_RX = re.compile(r"(?:https?://|www\.)\S+|\b[\w\-]+(?:\.[\w\-]+)*\.(?:com|net|org|io|ai|us|co|info|biz)\b(?:/\S*)?", re.I)
_FILETOK_RX = re.compile(r"\S+\.(?:htm|html|txt|xml|xsd|jpg|jpeg|gif|png|pdf)\b", re.I)
_MEMBER_RX = re.compile(r"(?:\[X\]:)?\b[A-Za-z0-9]+(?:Member|Axis|Domain)\b")
_ACC_RX = re.compile(r"\b\d{10}-\d{2}-\d{6}\b")
_CIK_RX = re.compile(r"(?<!\d)\d{10}(?!\d)")


def company_names(text: str) -> tuple[list[str], str | None] | list:
    """Registrant name from the 8-K cover (the capitalised words just before 'Exact name of registrant'), its core
    without legal suffixes, and the core's first word (how filings usually shorten it). Longest first."""
    m = _NAME_RX.search(text or "")
    if not m:
        return []
    toks = text[max(0, m.start() - 160):m.start()].split()
    name = []
    for w in reversed(toks):
        c = w.strip(",.;:()")
        if len(name) >= 10:
            break
        if not c or c in {"&", "and"}:                                # "Inc ." / "Bed Bath & Beyond"
            if c in {"&", "and"} and name:
                name.insert(0, c)
            continue
        if any(ch.isdigit() for ch in c) or not any(ch.isalpha() for ch in c):
            break
        if not (c[0].isupper() or c.lower() in _SUFFIX):
            break
        name.insert(0, c)
    while name and name[0] in {"&", "and"}:
        name.pop(0)
    if not name:
        return []
    full = " ".join(name)
    words = [w for w in name if w.lower() not in _SUFFIX]
    out = {full}
    if words:
        out.add(" ".join(words))
    words = [w for w in words if w not in {"&", "and"}]
    first = words[0] if words and (len(words[0]) >= 4 or (len(words[0]) == 3 and words[0].isupper())) else None
    if len(words) >= 2:
        out.add(" ".join(words[:2]))                                  # "Bed Bath", "NXP Semiconductors"
    return sorted((x for x in out if len(x) >= 3), key=len, reverse=True), first


def body_only_on(cfg: dict) -> bool:
    """Exam 10 gate (emci 16:10Z 2026-12-11): send only the filing BODY, cut by structure, not by blanking patterns."""
    return redact_on(cfg) and bool((settings(cfg).get("redact") or {}).get("body_only"))


_ITEM_RX = re.compile(r"(?i)\bitem\s+\d\.\d{2}\b")
_SIG_RX = re.compile(r"(?i)\bsignatures?\b\s+pursuant to the requirements|\bpursuant to the requirements of the securities exchange act")


def body_text_for(docs, items: str, max_chars: int) -> tuple[str, str]:
    """(body_text, raw_text_for_name_parsing). Works on ONE-LINE text (cached filings have no line breaks).
    Body = the 8-K from its first 'Item N.NN' heading to the signature block, plus every exhibit body. Document names
    become 'Document 1', 'Document 2'. URLs, e-mails, file names, XBRL tags, accessions and CIKs are blanked by
    redact() inline (token level), never by deleting whole lines."""
    raw = "\n\n".join(t for _, t in docs if t)
    parts = []
    for i, (_, t) in enumerate(docs, 1):
        if not t:
            continue
        if i == 1:                                                    # the 8-K itself: cut the cover page
            m = _ITEM_RX.search(t)
            if m:
                t = t[m.start():]
        sg = None
        for sg in _SIG_RX.finditer(t):                                # last signature block
            pass
        if sg is not None and sg.start() > 0:
            t = t[:sg.start()]
        body = t.strip()
        if body:
            parts.append(f"[Document {len(parts) + 1}]\n{body}")
    return f"8-K items: {items}\n\n" + "\n\n".join(parts)[:max_chars], raw


def redact(text: str, ticker: str, cfg: dict, names_from: str | None = None) -> str:
    if not redact_on(cfg) or not text:
        return text
    R = settings(cfg)["redact"]
    text = _EMAIL_RX.sub("[EMAIL]", text)                            # emails and web addresses: no bad-news value
    text = _URL_RX.sub("[URL]", text)
    text = _DOC_LABEL_RX.sub("[DOC]", text)                          # document file-name labels
    text = _FILE_RX.sub("[DOC]", text)                               # ticker-YYYYMMDD file names, any ticker/case
    text = _FILETOK_RX.sub("[DOC]", text)                            # any file name (exhibit header lines)
    text = _XBRL_RX.sub("[X]", text)                                 # company XBRL prefixes (old tickers too)
    text = _MEMBER_RX.sub("[X]", text)                               # XBRL members (TheHertzCorprationMember)
    found = company_names(names_from if names_from is not None else text)
    names, first = found if found else ([], None)
    names = sorted(set(names) | set((R.get("extra_names") or {}).get(ticker) or []), key=len, reverse=True)
    for n in names:                                                   # full name / core: any case
        text = re.sub(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])", "[COMPANY]", text, flags=re.I)
    for n in names:                                                   # joined-up forms: bedbathandbeyond, corescientific
        j = re.sub(r"[^A-Za-z]", "", n.replace("&", "and"))
        j2 = re.sub(r"[^A-Za-z]", "", n)
        for v in {j, j2}:
            if len(v) >= 6:
                text = re.sub(re.escape(v), "[COMPANY]", text, flags=re.I)
    if first:                                                         # short form: Title or CAPS only
        for v in {first.title(), first.upper(), first}:
            text = re.sub(r"(?<![A-Za-z])" + re.escape(v) + r"(?![A-Za-z])", "[COMPANY]", text)
    text = _ACC_RX.sub("[ACC]", text)
    text = _CIK_RX.sub("[CIK]", text)
    if ticker:
        text = re.sub(r"(?<![A-Za-z])" + re.escape(ticker) + r"(?![A-Za-z])", "[TICKER]", text)
        # any case, only where it is plainly the symbol: before - _ : . + digits/caps or in "(NYSE: x)" style
        text = re.sub(r"(?i)(?<![A-Za-z])" + re.escape(ticker) + r"(?=[-_:.][A-Za-z0-9])", "[TICKER]", text)
    text = _COMPACT_DATE_RX.sub("[DATE]", text)
    for rx in _DATE_RXS:
        text = rx.sub("[DATE]", text)
    if R.get("years", True):
        text = _YEAR_RX.sub("[YEAR]", text)
    return text


def layer_of(cfg: dict, ticker: str) -> str | None:
    """The ticker's AI-Complex layer (config filing_ai.layers.map); None = not mapped."""
    ext = bool(((cfg.get("driver_lab") or {}).get("ai_race") or {}).get("use_ext"))
    for name, L in ((settings(cfg).get("layers") or {}).get("map") or {}).items():
        if ticker in (L.get("tickers") or []) or (ext and ticker in (L.get("tickers_ext") or [])):
            return name
    return None


def _layer_map_for_id(cfg: dict) -> dict:
    """Layer map as it enters the label version: tickers_ext only counts while ai_race.use_ext is on, so exam 8 prompt
    ids stay valid with the dial off."""
    ext = bool(((cfg.get("driver_lab") or {}).get("ai_race") or {}).get("use_ext"))
    m = settings(cfg)["layers"]["map"]
    return m if ext else {k: {kk: vv for kk, vv in v.items() if kk != "tickers_ext"} for k, v in m.items()}


def layer_block(cfg: dict, ticker: str) -> str:
    """Per-ticker context for the reader and the critic (user message, so the system prompt stays cached): the layer,
    its bad-news taxonomy and like-for-like 0-10 anchors on the same scale. Empty when the dial is off or unmapped."""
    if not layers_on(cfg):
        return ""
    name = layer_of(cfg, ticker)
    if not name:
        return ""
    L = settings(cfg)["layers"]["map"][name]
    return (f"Company layer: {name.replace('_', ' ')}. Bad news typical for this layer: {L['taxonomy']}. "
            "Like-for-like badness anchors for this layer (0-10): "
            + "; ".join(f"{k} = {v}" for k, v in L["anchors"].items()) + ".\n")


def schema(cfg: dict) -> dict:
    sch = _schema(cfg)
    if two_stage_on(cfg):
        sch["required"].append("bad_severity")
        sch["properties"]["bad_severity"] = {"type": "string", "enum": list(settings(cfg)["two_stage"]["bins"])}
    if negatives_on(cfg):
        kinds = list(settings(cfg)["negatives_list"]["kinds"])
        sch["required"].append("material_negatives")
        sch["properties"]["material_negatives"] = {"type": "array", "items": {"type": "string", "enum": kinds}}
    return sch


def _schema(cfg: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": ["new_info", "category", "tone", "successor_named", "successor_type", "quote", "reason",
                         "confidence"],
            "properties": {
                "new_info": {"type": "boolean"},
                "successor_named": {"type": "string", "enum": ["yes", "no", "search", "not_an_exit"]},
                "successor_type": {"type": "string", "enum": ["internal", "external", "interim", "none"]},
                "category": {"type": "string", "enum": list(settings(cfg)["categories"])},
                "tone": {"type": "string", "enum": TONES},
                "quote": {"type": "string"},
                "reason": {"type": "string"},
                "confidence": {"type": "number"}}}


def system_prompt(cfg: dict) -> str:
    cats = ", ".join(settings(cfg)["categories"])
    return (
        "You label SEC Form 8-K filings for a research database. Read the filing text and judge it ONLY from what the "
        "text says, as an investor reading it on the filing date. Do not use anything you know about what happened "
        "to the company or its stock later.\n"
        "new_info: true only if the filing announces something NEW for this company. False for look-backs ('as "
        "previously disclosed'), boilerplate (bylaws, voting results, contract definitions such as 'cause', "
        "whistleblower carve-outs, risk-factor lists, bankruptcy-plan legal language), footnotes about old events, "
        "and routine items. Steps in an already-disclosed process (amended bankruptcy plans, court filings, settlement "
        "paperwork for a known lawsuit, progress updates) are not new unless the filing reveals a new outcome, such as "
        "a plan confirmed or rejected, or a settlement amount disclosed for the first time.\n"
        f"category: one of {cats}. Officer exits: *_SURPRISE = effective immediately or within weeks, moved aside to "
        "an 'advisor' role, or right after weak results; *_PLANNED = a retirement or handoff announced months ahead. "
        "CEO / CFO means the company's own top CEO or CFO; a division head, controller or other officer is "
        "OTHER_EXEC_EXIT; board members are DIRECTOR_CHANGE. ROUTINE = vote results, bylaws, pay paperwork.\n"
        "successor_named / successor_type: for an officer exit, whether the filing names a successor (yes, no, a "
        "search is under way) and whether that person is internal, external or interim; not_an_exit / none otherwise.\n"
        "tone: clear_bad = material bad news a typical investor would sell on (e.g. guidance cut, restatement, "
        "bankruptcy filing, regulator action, CEO or CFO pushed out, big lawsuit loss, new export ban hitting revenue); "
        "mild_bad = negative but minor (a surprise exit of another senior officer, a new settlement cost, an auditor "
        "dismissed); neutral_or_routine = includes planned exits, director changes and routine updates, which are "
        "tracked by category, not called bad; good; mixed = clearly both. Judge what is NEW in this filing: an "
        "amended plan in an ongoing bankruptcy, or an update in a known case, is not new bad news. Separation or pay "
        "terms for an exit announced in an earlier filing are not new. A change in how results are presented (a new "
        "non-GAAP method, a segment re-cut) is routine.\n"
        "Earnings reports: look past the headline. Bad news about the road ahead outranks a strong past quarter: "
        "next-quarter or full-year guidance below the quarter just reported or below the prior guide, a large "
        "impairment or write-down, or a segment turning to losses make the tone mild_bad (clear_bad if full-year "
        "guidance is cut or withdrawn), even next to record results. Use mixed only when a material forward-looking "
        "positive offsets it in the same filing.\n"
        + (("material_negatives: list EVERY new, material negative in the filing, even when the headline is good "
            "and even if you call the tone mixed or good: " + ", ".join(settings(cfg)["negatives_list"]["kinds"]) +
            ". Material = a typical investor would notice it on the day. List only what is NEW in this filing: a decline "
            "the filing calls in line with the prior outlook, a trend or plan already disclosed, or a charge announced "
            "before is not listed; list a charge only when the filing presents it as new and significant. "
            "Leave out costs that were already announced "
            "or reserved, routine deal expenses, a planned auditor rotation, planned exits with a named successor, "
            "and anything the filing says is unchanged. Empty list if there is none.\n") if negatives_on(cfg) else "")
        + (("bad_severity: grade how bad the NEW negative news is: none; watch = ordinary weather (a slump, a "
            "decline in line with the outlook, small margin pressure, a routine exit); moderate = a real but contained "
            "surprise; high = a surprise a typical investor would sell on (guidance cut or withdrawn, a large new "
            "charge or write-down, material weakness, cash or debt stress, a new legal or regulatory hit, a CEO or CFO "
            "pushed out). A loss or charge from the company's own chosen sale, exit or restructuring plan is moderate "
            "at most; an officer exit with a named successor is watch at most; a step in an already-known case "
            "(settlement of a known lawsuit, a further notice on filings already known to be late) is moderate at "
            "most. confidence is your confidence in this grade.\n") if two_stage_on(cfg) else "")
        + "quote: copy at most 30 words from the text that support your label.\n"
        "reason: one short sentence. confidence: 0 to 1.\n"
        "Do not estimate how much the stock will move.")


def prompt_id(cfg: dict) -> str:
    S = settings(cfg)
    b = {"p": system_prompt(cfg), "s": schema(cfg), "m": S["model"], "c": S["max_chars"]}
    if layers_on(cfg):                                  # the layer context is part of the label version
        b["layers"] = _layer_map_for_id(cfg)
    if critic_on(cfg):                                  # the critic and its rule are part of the label version
        C = S["critic"]
        b["critic"] = {"p": critic_prompt(cfg), "s": critic_schema(cfg), "m": C.get("model") or S["model"],
                       "rule": {k: C[k] for k in ("conf_hi", "conf_lo", "min_quote_chars", "exit_items", "successor_regex")}}
        if C.get("quote_match", "exact") != "exact":    # the matcher is part of the label version when not the default
            b["critic"]["quote"] = [C["quote_match"], C.get("quote_max_span", 1.6)]
        if cascade_on(cfg):
            b["critic"]["cascade"] = C["cascade"]
    if redact_on(cfg):                                  # redaction is part of the label version
        b["redact"] = S["redact"]
    blob = json.dumps(b, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:10]


def severity_two_stage(lab: dict, cfg: dict) -> float:
    """Two-stage rule (emci 17:42Z): only an event bin (high) at or above min_confidence is a bad-news event; watch /
    moderate rows are kept in the label store but get no severity (no event object). Precision over recall."""
    T = settings(cfg)["two_stage"]
    if not lab.get("new_info"):
        return np.nan
    if lab.get("bad_severity") in set(T["event_bins"]) and float(lab.get("confidence") or 0) >= float(T["min_confidence"]):
        return float(T["event_severity"])
    v = (settings(cfg).get("severity_of_tone") or {}).get(lab.get("tone"))
    return float(v) if v is not None and v > 0 else np.nan     # good news keeps its sign; mild bad never an event


def severity_of(tone: str, new_info: bool, cfg: dict, negatives=None) -> float:
    """tone -> severity via config (not new info = null). Size is measured later, never asked of the model.
    negatives_list dial: a filing that lists a material negative is at least negatives_severity, whatever the tone
    (exam 3: 9 of 11 misses were bad news the model saw, then called 'mixed')."""
    if not new_info:
        return np.nan
    v = (settings(cfg).get("severity_of_tone") or {}).get(tone)
    v = float(v) if v is not None else np.nan
    NL = settings(cfg).get("negatives_list") or {}
    fk = NL.get("floor_kinds")
    if negatives_on(cfg) and negatives and fk is not None:      # only surprise-type kinds lift the floor
        negatives = [k for k in negatives if k in set(fk)]
    if negatives_on(cfg) and negatives:
        floor = float(NL["negatives_severity"])
        v = floor if not v == v or v > floor else v
    return v


def order_docs(docs, primary: str | None, cfg: dict):
    """8-K first, then the press release (EX-99), other exhibits, and contracts / bylaws (EX-10, EX-3, EX-4) last, so
    the max_chars cut never drops the news behind a pay agreement (fresh exam 2026-12-10: BA, HON CFO swaps)."""
    S = settings(cfg)
    first = re.compile(S.get("doc_order_first") or "$^", re.I)
    last = re.compile(S.get("doc_order_last") or "$^", re.I)

    def rank(nd):
        n = nd[0] or ""
        if primary and n == primary:
            return 0
        if first.search(n):
            return 1
        if last.search(n):
            return 3
        return 2
    return sorted(docs, key=rank)


def filing_text_for(docs, items: str, max_chars: int) -> str:
    """Documents in order (order_docs first), cut to max_chars (8-K news sits at the top of the cover/press release)."""
    body = "\n\n".join(f"[{n}]\n{t}" for n, t in docs if t)
    return f"8-K items: {items}\n\n{body[:max_chars]}"


def _rt(cfg: dict, ticker: str) -> str:
    return "[TICKER]" if redact_on(cfg) else ticker


def _rf(cfg: dict, filed: str) -> str:
    return "[DATE]" if redact_on(cfg) else filed


def make_call(cfg: dict):
    """Real Claude call (anthropic SDK; key via env or `ant auth login`, never stored or printed).
    Returns call(ticker, filed, text) -> dict or None (refusal / not finished)."""
    import anthropic
    S = settings(cfg)
    client = anthropic.Anthropic()
    sysp, sch = system_prompt(cfg), schema(cfg)
    gap = 1.0 / max(1, S["max_per_second"])

    def call(ticker: str, filed: str, text: str) -> dict | None:
        time.sleep(gap)
        r = client.messages.create(
            model=S["model"], max_tokens=S["max_tokens"],
            system=[{"type": "text", "text": sysp, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": S["effort"], "format": {"type": "json_schema", "schema": sch}},
            messages=[{"role": "user", "content": f"Company ticker: {_rt(cfg, ticker)}\n{layer_block(cfg, ticker)}"
                                                  f"Filing date: {_rf(cfg, filed)}\n\n{text}"}])
        if r.stop_reason != "end_turn":
            return None
        out = next((b.text for b in r.content if b.type == "text"), None)
        if not out:
            return None
        lab = json.loads(out)
        u = getattr(r, "usage", None)                   # measured tokens, for the cost per 1,000 filings
        if u is not None:
            lab["_in"] = int((u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
                             + (getattr(u, "cache_creation_input_tokens", 0) or 0))
            lab["_out"] = int(u.output_tokens or 0)
        return lab

    return call


# ---- exam 7 design (emci 18:25Z, docs/plans/driver-lab/EXAM7-design.md): critic pass on stage-1 positives ----
VETOS = ["successor_named", "chosen_sale_or_exit", "known_case_or_settlement", "not_new", "not_material", "none"]


def critic_on(cfg: dict) -> bool:
    return bool((settings(cfg).get("critic") or {}).get("enabled"))


def cascade_on(cfg: dict) -> bool:
    """Exam 8 arm B (EXAM8-design.md + 19:10Z amendment): critic also grades badness 0-10 on frozen anchors; tiers
    CONFIRMED / WATCH / CLEAN come from the grade, the verdict, the quote and the confidence."""
    return critic_on(cfg) and bool((settings(cfg)["critic"].get("cascade") or {}).get("enabled"))


def critic_schema(cfg: dict | None = None) -> dict:
    sch = {"type": "object", "additionalProperties": False,
           "required": ["verdict", "veto_reason", "evidence_quote", "confidence", "reason"],
           "properties": {"verdict": {"type": "string", "enum": ["uphold", "veto"]},
                          "veto_reason": {"type": "string", "enum": VETOS},
                          "evidence_quote": {"type": "string"},
                          "confidence": {"type": "number"},
                          "reason": {"type": "string"}}}
    if cfg is not None and cascade_on(cfg):
        sch["required"].append("grade")
        sch["properties"]["grade"] = {"type": "integer"}
    return sch


def grade_rubric(cfg: dict) -> str:
    """The frozen 0-10 anchors from config (critic.cascade.anchors), as prompt text."""
    A = settings(cfg)["critic"]["cascade"]["anchors"]
    return ("\ngrade: 0 to 10, how bad the NEW company-specific news in this filing is, on these fixed anchors: "
            + "; ".join(f"{k} = {v}" for k, v in A.items())
            + ". Grade the text as read on the filing date; never the stock's later move.")


def critic_prompt(cfg: dict | None = None) -> str:
    extra = grade_rubric(cfg) if cfg is not None and cascade_on(cfg) else ""
    return _critic_prompt() + extra


def _critic_prompt() -> str:
    return (
        "You are the DEFENCE in a two-step review of an SEC 8-K filing. A first reader (the prosecution) flagged it as "
        "NEW, material bad news for the company. Your job is to test that flag against the filing text only, as an "
        "investor reading it on the filing date. Do not use anything you know about what happened later.\n"
        "Veto the flag when any of these is true: successor_named = the bad news is an officer exit and the filing "
        "names the successor; chosen_sale_or_exit = the loss or charge comes from a business the company chose to sell, "
        "exit or restructure; known_case_or_settlement = it is a step in a lawsuit, investigation, bankruptcy or "
        "late-filing matter already known before this filing; not_new = the negative was disclosed or guided before; "
        "not_material = a typical investor would not sell on it (ordinary decline in line with the outlook, small "
        "margin pressure).\n"
        "Uphold the flag when the filing carries a surprise negative: guidance cut or withdrawn, a large new charge or "
        "write-down not from a chosen exit, material weakness or restatement, cash or debt stress, a new legal or "
        "regulatory hit, results well below the company's own prior guide, a CEO or CFO pushed out with no successor.\n"
        "evidence_quote: if you uphold, copy the ONE sentence from the filing that carries the surprise negative, word "
        "for word (it is checked against the text). If you veto, copy the sentence that supports the veto.\n"
        "confidence: 0 to 1, how sure you are of your verdict. reason: one short sentence.")


def make_critic_call(cfg: dict):
    """Real critic call (same key handling as make_call). critic(ticker, filed, text, stage1) -> dict or None."""
    import anthropic
    S, C = settings(cfg), settings(cfg)["critic"]
    client = anthropic.Anthropic()
    sysp, sch = critic_prompt(cfg), critic_schema(cfg)
    gap = 1.0 / max(1, S["max_per_second"])

    def critic(ticker: str, filed: str, text: str, stage1: dict) -> dict | None:
        time.sleep(gap)
        s1 = {k: stage1.get(k) for k in ("category", "tone", "material_negatives", "quote", "reason")}
        r = client.messages.create(
            model=C.get("model") or S["model"], max_tokens=S["max_tokens"],
            system=[{"type": "text", "text": sysp, "cache_control": {"type": "ephemeral"}}],
            output_config={"effort": S["effort"], "format": {"type": "json_schema", "schema": sch}},
            messages=[{"role": "user", "content": f"Company ticker: {_rt(cfg, ticker)}\n{layer_block(cfg, ticker)}"
                                                  f"Filing date: {_rf(cfg, filed)}\n"
                                                  f"Prosecution's flag: {json.dumps(s1)}\n\n{text}"}])
        if r.stop_reason != "end_turn":
            return None
        out = next((b.text for b in r.content if b.type == "text"), None)
        if not out:
            return None
        c = json.loads(out)
        u = getattr(r, "usage", None)
        if u is not None:
            c["_in"] = int((u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
                           + (getattr(u, "cache_creation_input_tokens", 0) or 0))
            c["_out"] = int(u.output_tokens or 0)
        return c

    return critic


def _norm(x: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\u2018\u2019\u201c\u201d]", "'", str(x))).strip().lower()


def quote_in_text(quote: str, text: str, min_chars: int = 20, mode: str = "exact", max_span: float = 1.6) -> bool:
    """The evidence quote must appear in the text SENT.
    exact: word for word (whitespace / curly quotes normalised).
    ordered (exam 8 finding, dial critic.quote_match): every word and number of the quote appears in the SAME ORDER
    inside one stretch of the text no longer than max_span x the quote's length. This forgives what the model drops
    when it copies (footnote markers "(1)", bullets, "Inc. ('X')" asides, flattened table cells), never a word or
    number that is not there or out of order."""
    q = _norm(quote).strip(" .\"'")
    if len(q) < min_chars:
        return False
    t = _norm(text)
    if q in t:
        return True
    if mode != "ordered":
        return False
    qt, tt = _tokens(q), _tokens(t)
    if not qt:
        return False
    span = max(len(qt) + 3, int(len(qt) * max_span))
    first = qt[0]
    for i, w in enumerate(tt):
        if w != first:
            continue
        j, k = i + 1, 1
        while k < len(qt) and j < len(tt) and j - i < span:
            if tt[j] == qt[k]:
                k += 1
            j += 1
        if k == len(qt):
            return True
    return False


def _tokens(x: str) -> list[str]:
    """Words and numbers only (punctuation, bullets and footnote brackets dropped): '$4.25' -> '4.25', '(5.5)%' -> '5.5'."""
    return re.findall(r"[a-z]+|\d+(?:[.,]\d+)*", x)


def prefilter(items: str, stage1: dict, text: str, cfg: dict) -> str | None:
    """Deterministic veto for safe shapes checkable by code (logged by name). None = no veto.
    exit_with_successor: an exit-only filing (items within exit_items) whose text names a successor."""
    C = settings(cfg)["critic"]
    codes = {c.strip() for c in str(items or "").split(",") if c.strip()}
    exit_only = codes and codes <= set(C["exit_items"])
    if exit_only and str(stage1.get("category", "")).endswith(("EXIT_SURPRISE", "EXIT_PLANNED", "OTHER_EXEC_EXIT")):
        if re.search(C["successor_regex"], text, flags=re.I):
            return "exit_with_successor"
    return None


def final_severity(stage1_sev: float, items: str, stage1: dict, text: str, crit: dict | None, cfg: dict) -> dict:
    """Stage-1 positive -> event only if no pre-filter veto, critic upholds, the evidence quote is verbatim in the
    text, and critic confidence >= hi; confidence in [lo, hi) = abstain (watch tier, no event). Precision over recall.
    `tier` is always the exam 7 rule (arm A). With the cascade dial on, `cascade_tier` (arm B) is added and decides
    `severity`: only CONFIRMED is an event."""
    out = _final_exam7(stage1_sev, items, stage1, text, crit, cfg)
    if not cascade_on(cfg):
        return out
    K = settings(cfg)["critic"]["cascade"]
    g = (crit or {}).get("grade")
    g = float(g) if isinstance(g, (int, float)) and not isinstance(g, bool) else np.nan
    out["grade"] = g
    if not (stage1_sev == stage1_sev and stage1_sev < 0):
        ct = "clean"
    elif out["prefilter"]:
        ct = K["prefilter_tier"]
    elif not crit:
        ct = K["unreviewed_tier"]
    elif out["critic_verdict"] != "uphold":
        ct = K["veto_tier"]
    elif g != g:
        ct = K["unreviewed_tier"]                                         # no grade = cannot confirm
    elif (g >= float(K["confirm_min_grade"]) and out["evidence_ok"]
          and (out["critic_conf"] or 0) >= float(settings(cfg)["critic"]["conf_hi"])):
        ct = "confirmed"
    elif g >= float(K["watch_min_grade"]) or g >= float(K["confirm_min_grade"]):
        ct = "watch"                                                      # 4-6, or 7+ without quote / confidence
    else:
        ct = "clean"
    out["cascade_tier"] = ct
    out["severity"] = stage1_sev if ct == "confirmed" else np.nan
    return out


def _final_exam7(stage1_sev: float, items: str, stage1: dict, text: str, crit: dict | None, cfg: dict) -> dict:
    C = settings(cfg)["critic"]
    out = {"prefilter": None, "critic_verdict": None, "veto_reason": None, "evidence_quote": None,
           "evidence_ok": None, "critic_conf": None, "tier": None, "severity": stage1_sev}
    if not (stage1_sev == stage1_sev and stage1_sev < 0):
        return out
    pf = prefilter(items, stage1, text, cfg)
    if pf:
        return {**out, "prefilter": pf, "tier": "watch", "severity": np.nan}
    if not crit:
        return {**out, "tier": "unreviewed", "severity": np.nan}       # no critic answer = no event
    ok = quote_in_text(crit.get("evidence_quote", ""), text, int(C["min_quote_chars"]),
                       mode=C.get("quote_match", "exact"), max_span=float(C.get("quote_max_span", 1.6)))
    conf = float(crit.get("confidence") or 0)
    out.update(critic_verdict=crit.get("verdict"), veto_reason=crit.get("veto_reason"),
               evidence_quote=str(crit.get("evidence_quote", ""))[:400], evidence_ok=ok, critic_conf=conf)
    if crit.get("verdict") != "uphold":
        return {**out, "tier": "watch", "severity": np.nan}
    if not ok:
        return {**out, "tier": "watch", "severity": np.nan}            # no quotable sentence -> watch
    if conf >= float(C["conf_hi"]):
        return {**out, "tier": "event", "severity": stage1_sev}
    if conf >= float(C["conf_lo"]):
        return {**out, "tier": "abstain", "severity": np.nan}
    return {**out, "tier": "watch", "severity": np.nan}


def read_labels(root: Path, ticker: str) -> pd.DataFrame | None:
    p = root / "store" / "filings_ai" / f"{ticker}.parquet"
    return pd.read_parquet(p) if p.exists() else None


def candidates(cfg: dict, root: Path, ticker: str) -> pd.DataFrame:
    """Scored 8-Ks (current filing_text rules) to label: all of them, or only those with a negative keyword hit."""
    sc = FT.read_text_scores(root, ticker)
    if sc is None or not len(sc):
        return pd.DataFrame(columns=["accession", "filed", "items", "severity"])
    sc = sc[sc["rules_id"] == FT.rules_id(cfg)]
    if settings(cfg).get("candidates") == "negative_hits":
        sc = sc[sc["severity"] < 0]
    return sc.reset_index(drop=True)


def label(cfg: dict, root: Path, call, tickers: list[str], limit: int | None = None, log=print,
          gold: pd.DataFrame | None = None, start: str | None = None, end: str | None = None, critic=None,
          budget_usd: float | None = None) -> dict:
    """Label not-yet-labelled candidate 8-Ks from CACHED text only (no SEC calls). Saved every save_every filings.
    gold = only filings matching these (ticker, filed, items) rows: the hand-check exam, run first."""
    S = settings(cfg)
    pid = prompt_id(cfg)
    out_dir = root / "store" / "filings_ai"
    out_dir.mkdir(parents=True, exist_ok=True)
    every = int(S.get("save_every") or 25)
    res = {}
    spent, stopped, spent_prev = 0.0, False, 0.0
    pin = (S.get("price_in_per_mtok") or {}).get(S["model"]) or 0.0
    pout = (S.get("price_out_per_mtok") or {}).get(S["model"]) or 0.0
    for t in tickers:
        if stopped:
            break
        cand = candidates(cfg, root, t)
        if gold is not None:
            days = set(pd.to_datetime(gold.loc[gold["ticker"] == t, "filed"]).dt.date.astype(str))
            cand = cand[[str(pd.Timestamp(f).date()) in days for f in cand["filed"]]]
        if start or end:                                # e.g. the calendar pilot year only
            f = pd.to_datetime(cand["filed"])
            cand = cand[(f >= pd.Timestamp(start or "1900-01-01")) & (f <= pd.Timestamp(end or "2100-01-01"))]
        old = read_labels(root, t)
        keep = old.reset_index(drop=True) if old is not None and len(old) else None   # every prompt version is kept
        done = set(keep.loc[keep["prompt_id"] == pid, "accession"]) if keep is not None else set()
        fil = read_filings(root, t)
        prim = dict(zip(fil["accession"].astype(str), fil["primary_doc"])) if fil is not None and "primary_doc" in fil else {}
        todo = cand[~cand["accession"].isin(done)]
        if limit is not None:
            todo = todo.head(limit)
        rows, failed, nocache = [], 0, 0

        def save():
            new = pd.DataFrame(rows, columns=COLS)
            allr = pd.concat([keep, new], ignore_index=True) if keep is not None and len(keep) and len(new) else (
                keep if keep is not None and len(keep) else new)
            tmp = out_dir / f"{t}.parquet.tmp"
            allr.to_parquet(tmp, index=False)
            tmp.replace(out_dir / f"{t}.parquet")
            return allr

        for r in todo.itertuples(index=False):
            docs = FT._read_cache(root, t, str(r.accession))
            if docs is None:
                nocache += 1
                continue
            ordered = order_docs(docs, prim.get(str(r.accession)), cfg)
            if body_only_on(cfg):                                         # body-only strip, names parsed from the raw cover
                text, raw = body_text_for(ordered, r.items, int(S["max_chars"]))
                text = redact(text, t, cfg, names_from=raw)
            else:
                text = filing_text_for(ordered, r.items, int(S["max_chars"]))
                text = redact(text, t, cfg)                               # dial redact (anchor calibration)
            if body_only_on(cfg) and len(text) < int(settings(cfg)["redact"].get("min_body_chars", 300)):
                nocache += 1                                              # never send an empty body to the model
                log(f"{t} {r.accession}: body too short ({len(text)} chars), skipped")
                continue
            if budget_usd is not None and spent >= budget_usd:            # hard cap: stop, save, report
                stopped = True
                log(f"BUDGET CAP ${budget_usd:.2f} reached (spent ${spent:.2f}): stopping before {t} {r.accession}")
                break
            filed = str(pd.Timestamp(r.filed).date())
            try:
                lab = call(t, filed, text)
            except Exception as e:  # noqa: BLE001 - one filing failing never stops the rest
                failed += 1
                log(f"{t} {r.accession}: FAILED {str(e)[:120]}")
                continue
            if not lab or lab.get("tone") not in TONES:
                failed += 1
                continue
            sev1 = (severity_two_stage(lab, cfg) if two_stage_on(cfg) else
                    severity_of(lab["tone"], bool(lab["new_info"]), cfg, lab.get("material_negatives")))
            crit_cols, cin, cout = {}, 0, 0
            if critic_on(cfg):
                crit = None
                if sev1 == sev1 and sev1 < 0 and not prefilter(r.items, lab, text, cfg) and critic is not None:
                    try:
                        crit = critic(t, filed, text, lab)
                    except Exception as e:  # noqa: BLE001
                        log(f"{t} {r.accession}: critic FAILED {str(e)[:120]}")
                    cin, cout = (crit or {}).get("_in", 0), (crit or {}).get("_out", 0)
                crit_cols = final_severity(sev1, r.items, lab, text, crit, cfg)
            rows.append({"ticker": t, "accession": str(r.accession), "filed": r.filed, "items": r.items,
                         "new_info": bool(lab["new_info"]), "category": lab["category"], "tone": lab["tone"],
                         "stage1_severity": sev1,
                         **{k: v for k, v in crit_cols.items() if k != "severity"},
                         "severity": crit_cols.get("severity", sev1) if crit_cols else sev1,
                         "bad_severity": lab.get("bad_severity"),
                         "material_negatives": ";".join(lab.get("material_negatives") or []) or None,
                         "successor_named": lab.get("successor_named"), "successor_type": lab.get("successor_type"),
                         "quote": str(lab["quote"])[:400], "reason": str(lab["reason"])[:300],
                         "confidence": float(lab["confidence"]), "chars_sent": len(text),
                         "in_tokens": (lab.get("_in") or 0) + cin, "out_tokens": (lab.get("_out") or 0) + cout,
                         "model": S["model"],
                         "prompt_id": pid, "labelled_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            spent += ((lab.get("_in") or 0) + cin) * pin / 1e6 + ((lab.get("_out") or 0) + cout) * pout / 1e6
            if len(rows) % every == 0:
                save()
        allr = save()
        res[t] = {"spent_usd": round(spent - spent_prev, 4), "budget_stopped": stopped, "labelled": len(rows), "failed": failed, "not_cached": nocache, "total": len(allr),
                  "chars": int(sum(r["chars_sent"] for r in rows)),
                  "in_tokens": int(sum(r["in_tokens"] or 0 for r in rows)),
                  "out_tokens": int(sum(r["out_tokens"] or 0 for r in rows))}
        spent_prev = spent
        log(f"{t}: {len(rows)} labelled ({failed} failed, {nocache} not cached), {len(allr)} total")
    return res



# ---- exam 10 gates (emci 16:10Z 2026-12-11): no silent re-read, budget printed first, hard cap ----
def _components(cfg: dict) -> dict:
    """One short hash per part of the label version, so a change can be NAMED before any re-read."""
    S = settings(cfg)
    h = lambda o: hashlib.sha1(json.dumps(o, sort_keys=True, default=str).encode()).hexdigest()[:8]  # noqa: E731
    c = {"stage1_prompt": h(system_prompt(cfg)), "schema": h(schema(cfg)), "model": h(S["model"]), "max_chars": h(S["max_chars"])}
    if layers_on(cfg):
        c["layers"] = h(_layer_map_for_id(cfg))
    if critic_on(cfg):
        C = S["critic"]
        c["critic"] = h({"p": critic_prompt(cfg), "s": critic_schema(cfg), "m": C.get("model") or S["model"],
                         "q": [C.get("quote_match", "exact"), C.get("quote_max_span", 1.6)],
                         "cascade": C.get("cascade") if cascade_on(cfg) else None})
    if redact_on(cfg):
        c["redact"] = h(S["redact"])
    return c


def plan_run(cfg: dict, root: Path, tickers: list[str], gold: pd.DataFrame | None = None, start=None, end=None,
             limit=None) -> dict:
    """What a run WOULD read, with no API call: filings to read, already labelled under this exact version, the
    components that changed since the last recorded version, and the estimated and capped cost."""
    S, B = settings(cfg), settings(cfg).get("budget") or {}
    pid = prompt_id(cfg)
    todo = done = older = nocache = 0
    for t in tickers:
        cand = candidates(cfg, root, t)
        if gold is not None:
            days = set(pd.to_datetime(gold.loc[gold["ticker"] == t, "filed"]).dt.date.astype(str))
            cand = cand[[str(pd.Timestamp(f).date()) in days for f in cand["filed"]]]
        if start or end:
            f = pd.to_datetime(cand["filed"])
            cand = cand[(f >= pd.Timestamp(start or "1900-01-01")) & (f <= pd.Timestamp(end or "2100-01-01"))]
        old = read_labels(root, t)
        have = set(old.loc[old["prompt_id"] == pid, "accession"]) if old is not None and len(old) else set()
        had_other = set(old["accession"]) - have if old is not None and len(old) else set()
        td = cand[~cand["accession"].isin(have)]
        if limit is not None:
            td = td.head(limit)
        todo += len(td)
        done += int(cand["accession"].isin(have).sum())
        older += int(td["accession"].isin(had_other).sum())             # read before under ANOTHER version = a re-read
    man = _read_manifest(root)
    cur = _components(cfg)
    last = man.get("last") or {}
    changed = sorted(k for k in set(cur) | set(last.get("components", {})) if cur.get(k) != (last.get("components") or {}).get(k)) \
        if last and last.get("prompt_id") != pid else []
    per_1k = float(B.get("usd_per_1000", 0) or 0)
    est = round(todo * per_1k / 1000, 2)
    cap = B.get("cap_usd")
    return {"prompt_id": pid, "to_read": todo, "already_labelled": done, "re_reads": older, "changed": changed,
            "est_usd": est, "cap_usd": cap, "per_1000": per_1k, "over_cap": cap is not None and est > float(cap)}


def gate_check(plan: dict, reason: str | None, confirm: bool) -> tuple[bool, list[str]]:
    """(ok, lines). Refuses: nothing to read; any re-read without a reason; estimate over the cap; no --confirm."""
    L = [f"version {plan['prompt_id']}: {plan['to_read']} filings to read, {plan['already_labelled']} already labelled "
         f"under this exact version (never re-read), {plan['re_reads']} would RE-READ filings labelled under an older version",
         f"changed since last recorded run: {', '.join(plan['changed']) or 'nothing recorded / nothing changed'}",
         f"estimated API credit ${plan['est_usd']} at ${plan['per_1000']}/1,000 filings; hard cap "
         f"{'$' + str(plan['cap_usd']) if plan['cap_usd'] is not None else 'NOT SET'}"]
    ok = True
    if plan["to_read"] == 0:
        L.append("REFUSED: nothing to read."); ok = False
    if plan["re_reads"] and not (reason or "").strip():
        L.append("REFUSED: this re-reads filings already labelled under an older version; give --reason '<why>'."); ok = False
    if plan["cap_usd"] is None:
        L.append("REFUSED: no budget cap (driver_lab.filing_ai.budget.cap_usd)."); ok = False
    elif plan["over_cap"]:
        L.append("REFUSED: estimate is over the cap."); ok = False
    if ok and not confirm:
        L.append("DRY RUN: nothing sent. Add --confirm to run."); ok = False
    return ok, L


def _manifest_path(root: Path) -> Path:
    return root / "store" / "filings_ai" / "_runs.json"


def _read_manifest(root: Path) -> dict:
    p = _manifest_path(root)
    return json.loads(p.read_text()) if p.exists() else {}


def record_run(cfg: dict, root: Path, reason: str | None, plan: dict, spent: float) -> None:
    """Append-only run log + the 'last' components, so the next run can say what changed."""
    m = _read_manifest(root)
    ent = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "prompt_id": plan["prompt_id"],
           "components": _components(cfg), "reason": reason, "read": plan["to_read"], "est_usd": plan["est_usd"],
           "spent_usd": round(spent, 4)}
    m.setdefault("runs", []).append(ent)
    m["last"] = ent
    p = _manifest_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(m, indent=1))


def gold_agreement(labels: pd.DataFrame, gold: pd.DataFrame) -> dict:
    """gold: ticker, filed, real_bad (1/0) from the hand check (items optional, for reading only). Matched on ticker +
    filing DAY (events are day-level): AI says bad when any of that day's filings has severity < 0.
    Returns n, agreement, precision, recall, unmatched, rows."""
    lab = labels.copy()
    lab["filed"] = pd.to_datetime(lab["filed"]).dt.date.astype(str)
    lab = lab.sort_values("severity", na_position="last").drop_duplicates(["ticker", "filed"])   # most negative first
    g = gold.copy()
    g["filed"] = pd.to_datetime(g["filed"]).dt.date.astype(str)
    m = g.merge(lab.drop(columns=["items"], errors="ignore"), on=["ticker", "filed"], how="left")
    m["ai_bad"] = m["severity"].lt(0).astype(int)
    m["matched"] = m["tone"].notna()
    mm = m[m["matched"]]
    if not len(mm):
        return {"n": 0, "agreement": np.nan, "precision": np.nan, "recall": np.nan, "unmatched": len(m), "rows": m}
    tp = int(((mm["ai_bad"] == 1) & (mm["real_bad"] == 1)).sum())
    fp = int(((mm["ai_bad"] == 1) & (mm["real_bad"] == 0)).sum())
    fn = int(((mm["ai_bad"] == 0) & (mm["real_bad"] == 1)).sum())
    return {"n": len(mm), "agreement": float((mm["ai_bad"] == mm["real_bad"]).mean()),
            "precision": tp / (tp + fp) if tp + fp else np.nan, "recall": tp / (tp + fn) if tp + fn else np.nan,
            "unmatched": int((~m["matched"]).sum()), "rows": m}


def shock_x(root: Path, ticker: str, days: pd.Series, bench: str = "SPY", norm_days: int = 60) -> pd.Series:
    """Most negative excess move vs the benchmark on the filing day or the next trading day (after-close filings land
    on the next day), in x-normal units (average |excess| over norm_days BEFORE). Used ONLY to choose which filings go
    into an exam (bad news is rare); the label itself is read from the text, never from the move. NaN = no prices."""
    from .spill_days import _closes
    s, b = _closes(root, ticker), _closes(root, bench)
    if s is None or b is None:
        return pd.Series(np.nan, index=days.index)
    ex = (s.pct_change() - b.pct_change()).dropna()
    norm = ex.abs().rolling(norm_days, min_periods=20).mean().shift(1)
    xn = ex / norm
    out = []
    for d in pd.to_datetime(days):
        i = xn.index.searchsorted(d)
        w = xn.iloc[i:i + 2]
        out.append(float(w.min()) if len(w) and w.notna().any() else np.nan)
    return pd.Series(out, index=days.index)


def fresh_sample(cfg: dict, root: Path, tickers: list[str], gold: pd.DataFrame | None, n: int = 60,
                 seed: int = 20261211, neg_share: float = 0.5, shock_share: float = 0.0, shock_min_x: float = -2.0,
                 exclude: set | None = None, skip_day=None) -> pd.DataFrame:
    """A NEW exam: random cached 8-Ks not in the gold set (nor in `exclude`, filing days used by earlier exams).
    shock_share of it comes from filings followed by a big down move (<= shock_min_x normal days; bad news is rare,
    this is how an exam reaches enough real cases), then neg_share from filings with a negative keyword hit, the rest
    at random. Returned with a neutral excerpt (the item text, never the AI's label, quote or the move) so the hand
    check is blind."""
    frames = []
    gdays = set(exclude or ())
    if gold is not None:
        gdays |= set(zip(gold["ticker"], pd.to_datetime(gold["filed"]).dt.date.astype(str)))
    for t in tickers:
        sc = FT.read_text_scores(root, t)
        if sc is None or not len(sc):
            continue
        sc = sc[sc["rules_id"] == FT.rules_id(cfg)].copy()
        sc["day"] = pd.to_datetime(sc["filed"]).dt.date.astype(str)
        sc = sc[[(t, d) not in gdays and not (skip_day and skip_day(t, d)) for d in sc["day"]]]   # burned / holdout
        if shock_share > 0 and len(sc):
            sc["shock_x"] = shock_x(root, t, sc["day"])
        frames.append(sc)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    day_urls = df.groupby(["ticker", "day"])["url"].agg(lambda u: " | ".join(str(x) for x in u))
    df = df.drop_duplicates(["ticker", "day"])          # one filing day = one exam row (labels are day-level)
    s = pd.DataFrame()
    pools = {}
    if shock_share > 0 and "shock_x" in df:
        pool = df[df["shock_x"] <= shock_min_x]
        s = pool.sample(min(int(round(n * shock_share)), len(pool)), random_state=seed)
        pools["shock"] = len(pool)
        df = df.drop(s.index)
    left = n - len(s)
    neg = df[df["severity"] < 0]
    rest = df[~(df["severity"] < 0)]
    pools["neg"], pools["rest"] = len(neg), len(rest)
    a = neg.sample(min(int(round(left * neg_share)), len(neg)), random_state=seed)
    b = rest.sample(min(left - len(a), len(rest)), random_state=seed)
    extra = neg.drop(a.index).sample(min(left - len(a) - len(b), len(neg) - len(a)), random_state=seed)   # one side short
    pick = pd.concat([s.assign(samp_st="shock"), a.assign(samp_st="neg"), b.assign(samp_st="rest"), extra.assign(samp_st="neg")])
    taken = pick["samp_st"].value_counts().to_dict()
    out = []
    for r in pick.sort_values(["ticker", "filed"]).itertuples(index=False):
        docs = FT._read_cache(root, r.ticker, str(r.accession)) or []
        text = " ".join(x for _, x in docs[:1])
        i = text.lower().find("item ")
        j = next((m for m in range(i + 5, min(len(text), i + 400)) if text[m:m + 1].isdigit()), -1) if i >= 0 else -1
        start = i if j >= 0 else 0
        out.append({"ticker": r.ticker, "filed": r.day, "items": r.items,
                    "url": day_urls.get((r.ticker, r.day), r.url),   # every filing that day: the label is day-level
                    "excerpt": text[start:start + 700].strip(), "real_bad": None, "buried": None, "grade": None,
                    # sampling stratum + its pool size / rows taken: lets the check re-weight an enriched sheet back
                    # toward all filings (enrichment changes the base rate, so raw precision is not population precision)
                    "stratum": r.samp_st, "stratum_pool": pools.get(r.samp_st), "stratum_n": taken.get(r.samp_st)})
    return pd.DataFrame(out)


def cost_per_1000(cfg: dict, in_tokens: int, out_tokens: int, n: int) -> dict:
    """Measured tokens per filing -> USD per 1,000 filings at the configured model's list price (None = price unknown)."""
    S = settings(cfg)
    pin = (S.get("price_in_per_mtok") or {}).get(S["model"])
    pout = (S.get("price_out_per_mtok") or {}).get(S["model"])
    if not n or pin is None or pout is None:
        return {"usd_per_1000": None, "in_per_filing": in_tokens / n if n else None, "out_per_filing": out_tokens / n if n else None}
    usd = (in_tokens * pin + out_tokens * pout) / 1e6 / n * 1000
    return {"usd_per_1000": round(usd, 2), "in_per_filing": round(in_tokens / n), "out_per_filing": round(out_tokens / n)}


def gate(cfg: dict, r: dict, gold: pd.DataFrame) -> dict:
    """Exam gate: enough real bad cases, precision and recall each at their bar (agreement is reported, never the gate).
    Buried bad news (charges / write-downs inside otherwise-good reports, hand column `buried` = 1) gets its own line."""
    G = settings(cfg).get("gate") or {}
    rows = r["rows"]
    mm = rows[rows["matched"]] if len(rows) else rows
    n_bad = int(mm["real_bad"].sum()) if len(mm) else 0
    ok = (n_bad >= G.get("min_real_bad", 20) and r["precision"] == r["precision"] and r["recall"] == r["recall"]
          and r["precision"] >= G.get("min_precision", 0.75) and r["recall"] >= G.get("min_recall", 0.8))
    out = {"n_bad": n_bad, "pass": bool(ok), "buried_n": None, "buried_caught": None}
    if "buried" in mm and mm["buried"].notna().any():
        b = mm[(mm["buried"].fillna(0).astype(int) == 1) & (mm["real_bad"] == 1)]
        out["buried_n"], out["buried_caught"] = len(b), int(b["ai_bad"].sum())
    return out


def exam_extras(labels: pd.DataFrame, gold: pd.DataFrame, r: dict, cfg: dict | None = None) -> list[str]:
    """Exam 7 reporting: per-class precision, earnings vs not, stage-1 vs final exchange rate, critic tiers and
    confidence calibration (report only; nothing here changes a rule)."""
    rows = r["rows"]
    mm = rows[rows["matched"]] if len(rows) else rows
    out = []
    if not len(mm):
        return out

    def pr(d):
        tp = int(((d["ai_bad"] == 1) & (d["real_bad"] == 1)).sum())
        fp = int(((d["ai_bad"] == 1) & (d["real_bad"] == 0)).sum())
        fn = int(((d["ai_bad"] == 0) & (d["real_bad"] == 1)).sum())
        p = f"{tp / (tp + fp):.0%}" if tp + fp else "n/a"
        rc = f"{tp / (tp + fn):.0%}" if tp + fn else "n/a"
        return tp, fp, fn, p, rc

    out += ["Per class (precision / recall; flagged = AI bad):", "", "| class | real bad | flagged | right | false alarms | missed | precision | recall |",
            "|---|---|---|---|---|---|---|---|"]
    for cat, d in mm.groupby(mm["category"].fillna("?")):
        tp, fp, fn, p, rc = pr(d)
        if tp + fp + fn:
            out.append(f"| {cat} | {int(d['real_bad'].sum())} | {tp + fp} | {tp} | {fp} | {fn} | {p} | {rc} |")
    if cfg is not None and layers_on(cfg):              # emci 19:32Z: which layers the reader understands
        lay = mm["ticker"].map(lambda t: layer_of(cfg, t) or "unmapped")
        for name, d in mm.groupby(lay):
            tp, fp, fn, p, rc = pr(d)
            out.append(f"| layer: {name} | {int(d['real_bad'].sum())} | {tp + fp} | {tp} | {fp} | {fn} | {p} | {rc} |")
    earn = mm["items"].astype(str).str.contains("2.02", regex=False) if "items" in mm else pd.Series(False, index=mm.index)
    for name, d in (("earnings days (2.02)", mm[earn]), ("non-earnings days", mm[~earn])):
        tp, fp, fn, p, rc = pr(d)
        out.append(f"| **{name}** | {int(d['real_bad'].sum())} | {tp + fp} | {tp} | {fp} | {fn} | {p} | {rc} |")
    if "stage1_severity" in labels and labels["stage1_severity"].notna().any():
        s1 = gold_agreement(labels.assign(severity=labels["stage1_severity"]), gold)
        dp = (r["precision"] - s1["precision"]) * 100 if r["precision"] == r["precision"] and s1["precision"] == s1["precision"] else np.nan
        dr = (s1["recall"] - r["recall"]) * 100 if r["recall"] == r["recall"] and s1["recall"] == s1["recall"] else np.nan
        rate = f"{dr / dp:.2f} recall points per precision point" if dp and dp == dp and dp > 0 else "n/a"
        out += ["", f"Exchange rate: stage 1 alone precision {s1['precision']:.0%} / recall {s1['recall']:.0%} -> final "
                f"{r['precision']:.0%} / {r['recall']:.0%}; precision +{dp:.0f} pts cost {dr:.0f} recall pts ({rate})."]
    if "tier" in labels and labels["tier"].notna().any():
        lab = labels.copy()
        lab["filed"] = pd.to_datetime(lab["filed"]).dt.date.astype(str)
        g = gold.copy()
        g["filed"] = pd.to_datetime(g["filed"]).dt.date.astype(str)
        m = g.merge(lab, on=["ticker", "filed"], how="inner")
        m = m[m["tier"].notna()]
        out += ["", "Stage-1 positives by outcome (rows = filings):", "", "| tier | real bad | not bad |", "|---|---|---|"]
        for tier, d in m.groupby("tier"):
            out.append(f"| {tier} | {int((d['real_bad'] == 1).sum())} | {int((d['real_bad'] == 0).sum())} |")
        vr = m[m["veto_reason"].notna()].groupby("veto_reason")["real_bad"].agg(["count", "sum"])
        if len(vr):
            out += ["", "Veto reasons (count / of which real bad): " + "; ".join(f"{k} {int(v['count'])}/{int(v['sum'])}" for k, v in vr.iterrows())]
        c = m[m["critic_verdict"] == "uphold"].dropna(subset=["critic_conf"])
        if len(c):
            c = c.assign(bucket=pd.cut(c["critic_conf"], [0, 0.6, 0.7, 0.8, 0.9, 1.0], include_lowest=True))
            out += ["", "Calibration (critic upholds: stated confidence vs share really bad):", "",
                    "| confidence | n | really bad |", "|---|---|---|"]
            for b, d in c.groupby("bucket", observed=True):
                out.append(f"| {b} | {len(d)} | {d['real_bad'].mean():.0%} |")
    return out


# ---- exam 8 (EXAM8-design.md + emci 19:10Z amendment): hand grades, arm A vs arm B (cascade), re-weighting ----
def gold_with_grades(cfg: dict, gold: pd.DataFrame) -> pd.DataFrame:
    """A sheet with a hand `grade` (0-10) and no `real_bad`: real_bad = grade >= cascade.gold_bad_min_grade.
    An explicit real_bad always wins (older sheets are unchanged)."""
    g = gold.copy()
    if "grade" not in g:
        return g
    k = float((settings(cfg)["critic"].get("cascade") or {}).get("gold_bad_min_grade", 7))
    gr = pd.to_numeric(g["grade"], errors="coerce")
    rb = pd.to_numeric(g["real_bad"], errors="coerce") if "real_bad" in g else pd.Series(np.nan, index=g.index)
    g["real_bad"] = rb.where(rb.notna(), np.where(gr.notna(), (gr >= k).astype(float), np.nan))
    return g


def band(x, cfg: dict) -> str | None:
    """0-10 grade -> clean (<= watch_min-1) / watch / event band (cascade thresholds). None = no grade."""
    K = settings(cfg)["critic"]["cascade"]
    if x is None or x != x:
        return None
    return "event" if x >= K["confirm_min_grade"] else "watch" if x >= K["watch_min_grade"] else "clean"


def cascade_report(cfg: dict, labels: pd.DataFrame, gold: pd.DataFrame) -> tuple[list[str], dict]:
    """Arm A (exam 7 rule: tier == event) vs arm B (cascade: CONFIRMED precision, CONFIRMED+WATCH recall, WATCH share
    of stage-1 flags) on the same filings, day-level like gold_agreement. Report only; bars from cascade.bars."""
    K = settings(cfg)["critic"]["cascade"]
    B = K["bars"]
    lab = labels.copy()
    lab["filed"] = pd.to_datetime(lab["filed"]).dt.date.astype(str)
    rank = {"confirmed": 0, "watch": 1, "clean": 2}
    lab["_r"] = lab["cascade_tier"].map(rank).fillna(3)
    lab["_a"] = (lab["tier"] == "event").astype(int)
    lab["_flag"] = (pd.to_numeric(lab["stage1_severity"], errors="coerce") < 0).astype(int)
    day = lab.sort_values("_r").groupby(["ticker", "filed"]).agg(
        ctier=("cascade_tier", "first"), a=("_a", "max"), flag=("_flag", "max"), ai_grade=("grade", "max")).reset_index()
    g = gold.copy()
    g["filed"] = pd.to_datetime(g["filed"]).dt.date.astype(str)
    m = g.merge(day, on=["ticker", "filed"], how="inner")
    if not len(m):
        return ["Cascade: no matched rows."], {}
    rb = m["real_bad"].astype(int)
    conf = m["ctier"].eq("confirmed")
    cw = m["ctier"].isin(["confirmed", "watch"])
    pct = lambda a, b: a / b if b else np.nan                                              # noqa: E731
    res = {"n": len(m), "n_bad": int(rb.sum()),
           "confirmed_precision": pct(int((conf & (rb == 1)).sum()), int(conf.sum())),
           "cw_recall": pct(int((cw & (rb == 1)).sum()), int(rb.sum())),
           "confirmed_recall": pct(int((conf & (rb == 1)).sum()), int(rb.sum())),
           "watch_share": pct(int(m["ctier"].eq("watch").sum()), int(m["flag"].sum())),
           "watch_junk_share": np.nan,
           "a_precision": pct(int(((m["a"] == 1) & (rb == 1)).sum()), int(m["a"].sum())),
           "a_recall": pct(int(((m["a"] == 1) & (rb == 1)).sum()), int(rb.sum()))}
    # emci 03:04Z 2026-12-11 (post-exam-8 amendment, EXAM9-design Amendment 1): junk in WATCH = WATCH days the hand
    # graded clean (<= watch_min_grade - 1) / WATCH days. Dial watch_bar: share (pre-registered exam 8 bar) | junk.
    if "grade" in m:
        hg = pd.to_numeric(m["grade"], errors="coerce")
        wd = m["ctier"].eq("watch") & hg.notna()
        res["watch_junk_share"] = pct(int((wd & (hg < float(K["watch_min_grade"]))).sum()), int(wd.sum()))
    junk_mode = str(K.get("watch_bar", "share")) == "junk"
    watch_ok = (res["watch_junk_share"] <= B["watch_junk_max_share"] if junk_mode
                else res["watch_share"] <= B["watch_max_share"])
    ok = (res["n_bad"] >= (settings(cfg).get("gate") or {}).get("min_real_bad", 20)
          and res["confirmed_precision"] >= B["confirmed_precision"] and res["cw_recall"] >= B["cw_recall"]
          and bool(watch_ok))
    f = lambda v: "n/a" if v != v else f"{v:.0%}"                                           # noqa: E731
    out = ["## Exam 8: arm A (exam 7 rule) vs arm B (cascade)", "",
           f"{res['n']} matched days, {res['n_bad']} real bad (hand grade >= {K['gold_bad_min_grade']} or real_bad = 1).", "",
           "| | precision | recall | watch share of flags |", "|---|---|---|---|",
           f"| arm A: exam 7 event | {f(res['a_precision'])} | {f(res['a_recall'])} | |",
           f"| arm B: CONFIRMED | {f(res['confirmed_precision'])} (bar {B['confirmed_precision']:.0%}) | "
           f"{f(res['confirmed_recall'])} | {f(res['watch_share'])} (bar <= {B['watch_max_share']:.0%}) |",
           f"| arm B: CONFIRMED + WATCH | | {f(res['cw_recall'])} (bar {B['cw_recall']:.0%}) | |", "",
           f"Junk in WATCH (hand-graded clean / WATCH days): {f(res['watch_junk_share'])} "
           f"(bar <= {B.get('watch_junk_max_share', float('nan')):.0%}). Watch bar in use: "
           f"{'junk (emci 03:04Z amendment)' if junk_mode else 'share of flags (pre-registered)'}; both always printed.", "",
           f"Arm B bars: {'PASS' if ok else 'NOT YET'}" + ("" if res["n_bad"] >= 20 else " (too few real bad: plumbing check only)"), ""]
    if layers_on(cfg):
        out += ["Arm B by layer:", "", "| layer | days | real bad | CONFIRMED | right | CONFIRMED precision | C+W recall |",
                "|---|---|---|---|---|---|---|"]
        lay = m["ticker"].map(lambda t: layer_of(cfg, t) or "unmapped")
        for name, d in m.groupby(lay):
            rbd = d["real_bad"].astype(int)
            cd = d["ctier"].eq("confirmed")
            cwd = d["ctier"].isin(["confirmed", "watch"])
            out.append(f"| {name} | {len(d)} | {int(rbd.sum())} | {int(cd.sum())} | {int((cd & (rbd == 1)).sum())} | "
                       f"{f(pct(int((cd & (rbd == 1)).sum()), int(cd.sum())))} | "
                       f"{f(pct(int((cwd & (rbd == 1)).sum()), int(rbd.sum())))} |")
        out.append("")
    if "buried" in m and m["buried"].notna().any():
        bb = m[(pd.to_numeric(m["buried"], errors="coerce") == 1) & (rb == 1)]
        out.append(f"Buried bad news: arm A caught {int(bb['a'].sum())} of {len(bb)}; arm B CONFIRMED+WATCH "
                   f"{int(bb['ctier'].isin(['confirmed', 'watch']).sum())} of {len(bb)} (must not fall below arm A).")
    out += ["", "Tier by hand grade band (rows = days):", "", "| hand band | confirmed | watch | clean |", "|---|---|---|---|"]
    if "grade" in m:
        hb = pd.to_numeric(m["grade"], errors="coerce").map(lambda x: band(x, cfg))
        for b_ in ("event", "watch", "clean"):
            d = m[hb == b_]
            out.append(f"| {b_} | {int(d['ctier'].eq('confirmed').sum())} | {int(d['ctier'].eq('watch').sum())} | "
                       f"{int(d['ctier'].isin(['clean']).sum() + d['ctier'].isna().sum())} |")
        both = m[pd.to_numeric(m["grade"], errors="coerce").notna() & m["ai_grade"].notna()]
        if len(both):
            hb2 = pd.to_numeric(both["grade"]).map(lambda x: band(x, cfg))
            ab2 = both["ai_grade"].map(lambda x: band(x, cfg))
            res["band_agreement"] = float((hb2 == ab2).mean())
            out.append(f"\nGrade band agreement, hand vs critic (critic-graded days only, n {len(both)}): "
                       f"{res['band_agreement']:.0%}; exact within 1 point: "
                       f"{float((pd.to_numeric(both['grade']) - both['ai_grade']).abs().le(1).mean()):.0%}.")
    if {"stratum", "stratum_pool", "stratum_n"} <= set(m.columns) and m["stratum_pool"].notna().any():
        w = pd.to_numeric(m["stratum_pool"], errors="coerce") / pd.to_numeric(m["stratum_n"], errors="coerce")
        wc = w[conf]
        if wc.notna().any() and wc.sum():
            res["confirmed_precision_weighted"] = float((wc * (rb[conf] == 1)).sum() / wc.sum())
            out.append(f"Re-weighted to all filings (sampling strata): CONFIRMED precision "
                       f"{res['confirmed_precision_weighted']:.0%} (approximate: pools differ slightly per sheet).")
    res["pass"] = bool(ok)
    return out, res


def requote(cfg: dict, root: Path, labels: pd.DataFrame, mode: str = "ordered") -> pd.DataFrame:
    """POST-HOC look (exam 8 card, emci 23:44Z): re-check the stored critic quotes with another matcher and recompute
    the tiers from the STORED critic answers (no API call). Only upheld rows whose quote failed can change. The result is
    a diagnostic on an exam already seen: never a pass, never written to the label store."""
    c = json.loads(json.dumps(cfg))
    c["driver_lab"]["filing_ai"]["critic"]["quote_match"] = mode
    out = labels.copy()
    fixable = out["critic_verdict"].eq("uphold") & out["evidence_ok"].eq(False)
    prim = {}
    for i in out.index[fixable]:
        r = out.loc[i]
        t = r["ticker"]
        if t not in prim:
            fil = read_filings(root, t)
            prim[t] = dict(zip(fil["accession"].astype(str), fil["primary_doc"])) if fil is not None and "primary_doc" in fil else {}
        docs = FT._read_cache(root, t, str(r["accession"]))
        if docs is None:
            continue
        text = filing_text_for(order_docs(docs, prim[t].get(str(r["accession"])), cfg), r["items"], int(settings(cfg)["max_chars"]))
        crit = {"verdict": r["critic_verdict"], "veto_reason": r["veto_reason"], "evidence_quote": r["evidence_quote"],
                "confidence": r["critic_conf"], "grade": r.get("grade")}
        stage1 = {"category": r["category"]}
        new = final_severity(float(r["stage1_severity"]), r["items"], stage1, text, crit, c)
        for k in ("evidence_ok", "tier", "cascade_tier", "grade"):
            if k in new:
                out.at[i, k] = new[k]
        out.at[i, "severity"] = new["severity"]
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for k of n (nan, nan when n = 0)."""
    if not n:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def anchor_report(cfg: dict, labels: pd.DataFrame, gold: pd.DataFrame) -> tuple[list[str], dict]:
    """Seeded anchor calibration (emci 15:17Z 2026-12-11, EXAM10-design.md). Gold rows with anchor = 1 are known
    disasters (recall); anchor = 0 rows are the held blind days (precision / false alarms). seen = 1 anchors (ones that
    shaped the prompt) are reported apart and never scored. Report only; bars from filing_ai.anchors.bars."""
    A = settings(cfg)["anchors"]["bars"]
    K = settings(cfg)["critic"]["cascade"]
    lab = labels.copy()
    lab["filed"] = pd.to_datetime(lab["filed"]).dt.date.astype(str)
    rank = {"confirmed": 0, "watch": 1, "clean": 2}
    lab["_r"] = lab["cascade_tier"].map(rank).fillna(3)
    day = lab.sort_values("_r").groupby(["ticker", "filed"]).agg(ctier=("cascade_tier", "first"),
                                                                ai_grade=("grade", "max")).reset_index()
    g = gold.copy()
    g["filed"] = pd.to_datetime(g["filed"]).dt.date.astype(str)
    m = g.merge(day, on=["ticker", "filed"], how="left")
    anc = pd.to_numeric(m.get("anchor"), errors="coerce").fillna(0).astype(int) == 1
    seen = pd.to_numeric(m.get("seen", pd.Series(0, index=m.index)), errors="coerce").fillna(0).astype(int) == 1
    hg = pd.to_numeric(m.get("grade"), errors="coerce")
    conf = m["ctier"].eq("confirmed")
    cw = m["ctier"].isin(["confirmed", "watch"])
    f = lambda v: "n/a" if v != v else f"{v:.0%}"                                          # noqa: E731
    ci = lambda k, n: "n/a" if not n else "{:.0%}-{:.0%}".format(*wilson(k, n))            # noqa: E731
    sa = anc & ~seen
    na, ka, kcw = int(sa.sum()), int((sa & conf).sum()), int((sa & cw).sum())
    nolab = int((sa & m["ctier"].isna()).sum())
    bl = ~anc
    clean = bl & hg.notna() & (hg < float(K["watch_min_grade"]))
    bad = bl & (hg >= float(K["gold_bad_min_grade"]))
    fc = int((clean & conf).sum())
    wd = bl & m["ctier"].eq("watch") & hg.notna()
    junk = int((wd & (hg < float(K["watch_min_grade"]))).sum())
    res = {"anchors": na, "anchor_confirmed": ka / na if na else np.nan, "anchor_cw": kcw / na if na else np.nan,
           "anchors_unlabelled": nolab, "blind": int(bl.sum()), "blind_clean": int(clean.sum()),
           "blind_false_confirmed": fc / int(clean.sum()) if int(clean.sum()) else np.nan,
           "watch_junk_share": junk / int(wd.sum()) if int(wd.sum()) else np.nan,
           "blind_bad": int(bad.sum()), "blind_recall": int((bad & conf).sum()) / int(bad.sum()) if int(bad.sum()) else np.nan,
           "blind_precision": int((bl & conf & (hg >= float(K["gold_bad_min_grade"]))).sum()) / int((bl & conf).sum())
           if int((bl & conf).sum()) else np.nan}
    ok = (na > 0 and nolab == 0 and res["anchor_confirmed"] >= A["anchor_confirmed"]
          and res["blind_false_confirmed"] <= A["blind_false_confirmed_max"]
          and (res["watch_junk_share"] != res["watch_junk_share"] or res["watch_junk_share"] <= A["watch_junk_max_share"]))
    res["pass"] = bool(ok)
    gap = res["anchor_confirmed"] - res["blind_recall"] if na and res["blind_bad"] else np.nan
    res["memory_gap"] = gap
    out = ["## Anchor calibration (EXAM10-design.md)", "",
           "| measure | result | 95% band | bar |", "|---|---|---|---|",
           f"| anchors CONFIRMED (scored, n {na}) | {f(res['anchor_confirmed'])} | {ci(ka, na)} | >= {A['anchor_confirmed']:.0%} |",
           f"| anchors CONFIRMED + WATCH | {f(res['anchor_cw'])} | {ci(kcw, na)} | reported |",
           f"| blind false CONFIRMED on hand-clean days (n {int(clean.sum())}) | {f(res['blind_false_confirmed'])} | "
           f"{ci(fc, int(clean.sum()))} | <= {A['blind_false_confirmed_max']:.0%} |",
           f"| junk in WATCH (blind) | {f(res['watch_junk_share'])} | {ci(junk, int(wd.sum()))} | <= {A['watch_junk_max_share']:.0%} |",
           f"| blind CONFIRMED precision | {f(res['blind_precision'])} | {ci(int((bl & conf & (hg >= float(K['gold_bad_min_grade']))).sum()), int((bl & conf).sum()))} | informs, not a gate |",
           f"| blind recall on wild bad (n {res['blind_bad']}) | {f(res['blind_recall'])} | {ci(int((bad & conf).sum()), res['blind_bad'])} | informs |", "",
           f"Memory check: anchor recall minus wild recall = {f(gap)} (a big gap = the reader may remember famous outcomes).",
           f"Anchors with no AI label: {nolab} (must be 0).", "",
           f"Anchor calibration: {'PASS' if ok else 'NOT YET'}", ""]
    if "anchor_type" in m:
        out += ["| anchor type | n | CONFIRMED | C+W |", "|---|---|---|---|"]
        for t_, d in m[sa].groupby("anchor_type"):
            out.append(f"| {t_} | {len(d)} | {int(d['ctier'].eq('confirmed').sum())} | {int(d['ctier'].isin(['confirmed', 'watch']).sum())} |")
        out.append("")
    if seen.any():
        d = m[anc & seen]
        out.append(f"Seen anchors (shaped the prompt, not scored): {int(d['ctier'].eq('confirmed').sum())} of {len(d)} CONFIRMED.")
    out += ["", "| ticker | filed | type | hand | AI grade | tier |", "|---|---|---|---|---|---|"]
    for x in m[anc].itertuples(index=False):
        out.append(f"| {x.ticker} | {x.filed} | {getattr(x, 'anchor_type', '')} | {getattr(x, 'grade', '')} | "
                   f"{x.ai_grade} | {x.ctier} |")
    return out, res
