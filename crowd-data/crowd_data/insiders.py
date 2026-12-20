"""Insider open-market buys and sales from SEC Form 4 (free, EDGAR). Display only, $0, no model.
Codes kept: P = open-market purchase ("buy"), S = open-market sale ("sale"; "plan_sale" when the filing ticks the Rule 10b5-1 box
or its footnote says so, i.e. a pre-scheduled sale). Awards, exercises, tax withholding and gifts are left out on purpose: they are not
a choice to buy or sell in the market. Rate: shares filings.max_per_second (5/s, SEC allows 10/s) and the declared SEC_USER_AGENT."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

KEEP = {"P": "buy", "S": "sale"}
ESPP_RE = re.compile(r"employee stock purchase plan|stock purchase plan|\bESPP\b|administrator of the issuer", re.I)             # staff share plan buys are not a choice to buy
TAX_RE = re.compile(r"tax withholding|withholding tax|tax obligation|tax liabilit|satisfy.{0,60}tax|sell[- ]to[- ]cover|to cover.{0,40}tax", re.I)   # sale to pay tax on vested shares is not a view on the stock


def _t(node, path):
    x = node.find(path) if node is not None else None
    return None if x is None or x.text is None else x.text.strip()


def parse_form4(xml_text: str, accession: str = "") -> list[dict]:
    """Rows from one Form 4 document: non-derivative open-market buys and sales only."""
    root = ET.fromstring(xml_text)
    who = _t(root, "reportingOwner/reportingOwnerId/rptOwnerName")
    rel = root.find("reportingOwner/reportingOwnerRelationship")
    role = "director" if _t(rel, "isDirector") in ("1", "true") else "officer" if _t(rel, "isOfficer") in ("1", "true") else "owner"
    title = _t(rel, "officerTitle")
    plan_flag = (_t(root, "aff10b5One") or "").lower() in ("1", "true")
    notes = " ".join((n.text or "") for n in root.findall("footnotes/footnote"))
    fn = {f.get("id"): (f.text or "") for f in root.findall("footnotes/footnote")}
    out = []
    for tr in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        ids = {x.get("id") for x in tr.iter("footnoteId")}
        own = " ".join(fn.get(i, "") for i in ids)               # this transaction's own footnotes
        code = _t(tr, "transactionCoding/transactionCode")
        if code not in KEEP:
            continue
        shares, price = _t(tr, "transactionAmounts/transactionShares/value"), _t(tr, "transactionAmounts/transactionPricePerShare/value")
        try:
            sh = float(shares)
        except (TypeError, ValueError):
            continue
        px = float(price) if price not in (None, "") else None
        kind = KEEP[code]
        if kind == "buy" and ESPP_RE.search(own or notes if not ids else own):
            kind = "plan_buy"
        elif kind == "sale" and TAX_RE.search(own if ids else notes):
            kind = "tax_sale"
        elif kind == "sale" and (plan_flag or re.search(r"10b5-?1", notes, re.I)):
            kind = "plan_sale"
        out.append({"date": _t(tr, "transactionDate/value"), "who": who, "role": role, "title": title, "kind": kind, "shares": sh, "price": px,
                    "value": None if px is None else round(sh * px), "accession": accession})
    return out


def run(cfg: dict, root: Path, get_json, get_text, tickers: list[str] | None = None, today: date | None = None) -> dict:
    """Fetch and parse one ticker at a time into store/insiders/<TICKER>.json. Only the tickers named (config insiders.tickers by default)."""
    from .sources import sec_filings as SF
    I = cfg["insiders"]
    want = tickers or I["tickers"]
    if want == "frozen" or want == ["frozen"]:                  # the 39 frozen names (same list the Today board uses)
        from . import league_blind as LB
        want = list(LB.frozen_universe(cfg)["ticker"])
    names = [t.upper() for t in want]
    today = today or date.today()
    since = (today - timedelta(days=int(I["days_back"]))).isoformat()
    out_dir = Path(root) / "store" / "insiders"
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    cm = SF.cik_map(get_json(cfg["filings"]["tickers_url"]) or {})
    res = {}
    for t in names:
        cik = cm.get(t)
        if not cik:
            res[t] = {"ok": False, "why": "no CIK"}
            continue
        sub = get_json(cfg["filings"]["submissions_url"].format(cik=f"{cik:010d}")) or {}
        rec = (sub.get("filings") or {}).get("recent") or {}
        rows, n_f = [], 0
        for form, filed, acc, doc in zip(rec.get("form", []), rec.get("filingDate", []), rec.get("accessionNumber", []), rec.get("primaryDocument", [])):
            if form != "4" or filed < since:
                continue
            if n_f >= int(I["max_filings"]):
                break
            n_f += 1
            raw = out_dir / "raw" / f"{acc}.xml"
            if raw.exists():
                txt = raw.read_text(encoding="utf-8")
            else:
                txt = get_text(SF.ARCHIVE.format(cik=cik, acc=acc.replace("-", "")) + doc.split("/")[-1])      # the raw XML, not the styled page
                if not txt:
                    continue
                raw.write_text(txt, encoding="utf-8")
            try:
                rows += [dict(r, filed=filed) for r in parse_form4(txt, acc)]
            except ET.ParseError:
                continue
        rows.sort(key=lambda r: (r["date"] or "", r["accession"]))
        (out_dir / f"{t}.json").write_text(json.dumps({"ticker": t, "source": "SEC Form 4 (EDGAR)", "since": since, "filings_read": n_f, "rows": rows}, indent=1))
        res[t] = {"ok": True, "filings": n_f, "rows": len(rows)}
    return res


def load(root: Path, ticker: str) -> list[dict]:
    p = Path(root) / "store" / "insiders" / f"{ticker}.json"
    if not p.exists():
        return []
    return json.loads(p.read_text()).get("rows", [])
