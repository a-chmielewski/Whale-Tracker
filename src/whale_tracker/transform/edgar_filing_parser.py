"""Parse individual EDGAR filings fetched from the daily index.

Supports:
- **Form 3/4/5** — Ownership XML (per EDGAR Ownership XML Technical
  Specification v2).  The raw filing text is an SGML wrapper that contains
  one or more XML documents; the parser extracts the ``<ownershipDocument>``
  block and parses it.
- **Form 13D/13G** — These are mostly free-form HTML/text.  The parser
  extracts header-level metadata (filer, issuer, filing date, accession)
  and attempts to pull beneficial-ownership numbers when structured XML
  tags are present.
"""

import logging
import re
from typing import Any
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)


# ── helpers ──────────────────────────────────────────────────────────────


def _text(el: ET.Element | None) -> str | None:
    if el is None:
        return None
    t = (el.text or "").strip()
    return t if t else None


def _float(el: ET.Element | None) -> float | None:
    t = _text(el)
    if t is None:
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _int(el: ET.Element | None) -> int | None:
    t = _text(el)
    if t is None:
        return None
    try:
        return int(t)
    except ValueError:
        return None


def _bool_flag(el: ET.Element | None) -> int:
    t = _text(el)
    if t is None:
        return 0
    return 1 if t.lower() in ("1", "true", "yes") else 0


def _extract_xml_block(raw: str, root_tag: str) -> str | None:
    """Extract the first XML block enclosed by <root_tag>...</root_tag>."""
    pattern = re.compile(
        rf"<{root_tag}[\s>].*?</{root_tag}>", re.DOTALL | re.IGNORECASE
    )
    match = pattern.search(raw)
    return match.group(0) if match else None


# ── Form 3/4/5 (Ownership XML) ──────────────────────────────────────────


def _find(el: ET.Element, path: str) -> ET.Element | None:
    """Namespace-agnostic find; tries plain path first, then with common SEC ns."""
    result = el.find(path)
    if result is not None:
        return result
    # Try with common namespace
    ns_path = path.replace(
        "/", "/{http://www.sec.gov/cgi-bin/browse-edgar?action=getcompany}"
    )
    return el.find(ns_path)


_FILED_DATE_PATTERN = re.compile(r"<FILED>\s*(\d{8})", re.IGNORECASE)


def _extract_filed_date(raw_text: str) -> str | None:
    """Extract the EDGAR filing date from the SGML header <FILED> tag.

    The SGML wrapper always contains a line like ``<FILED>YYYYMMDD`` before
    the embedded XML.  Returns an ISO-format date string (YYYY-MM-DD) or None.
    """
    m = _FILED_DATE_PATTERN.search(raw_text)
    if m:
        val = m.group(1)
        return f"{val[:4]}-{val[4:6]}-{val[6:8]}"
    return None


def parse_ownership_xml(raw_text: str, accession_number: str) -> dict[str, Any] | None:
    """Parse a Form 3/4/5 ownership filing into canonical dicts.

    Returns a dict with keys matching the DB tables:
      - submission: dict for ``insider_submissions``
      - owners: list of dicts for ``insider_reporting_owners``
      - nonderiv_transactions: list of dicts for ``insider_nonderiv_transactions``
      - nonderiv_holdings: list of dicts for ``insider_nonderiv_holdings``
      - deriv_transactions: list of dicts for ``insider_deriv_transactions``
      - deriv_holdings: list of dicts for ``insider_deriv_holdings``
    """
    xml_str = _extract_xml_block(raw_text, "ownershipDocument")
    if xml_str is None:
        logger.warning("No <ownershipDocument> in filing %s", accession_number)
        return None

    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        logger.warning(
            "XML parse error for ownership doc %s", accession_number, exc_info=True
        )
        return None

    # ── submission ────────────────────────────────────────────────────
    issuer_el = root.find(".//issuer")
    submission = {
        "accession_number": accession_number,
        "filing_date": _extract_filed_date(raw_text),
        "form_type": _text(root.find(".//documentType")),
        "issuer_cik": _text(issuer_el.find("issuerCik"))
        if issuer_el is not None
        else None,
        "issuer_name": _text(issuer_el.find("issuerName"))
        if issuer_el is not None
        else None,
        "issuer_ticker": (
            _text(issuer_el.find("issuerTradingSymbol"))
            if issuer_el is not None
            else None
        ),
        "period_of_report": _text(root.find(".//periodOfReport")),
        "date_of_original": None,
        "no_securities_owned": 0,
        "not_subject_to_section_16": 0,
        "ingest_source": "EDGAR_DAILY",
        "region": "US",
    }

    # ── reporting owners ──────────────────────────────────────────────
    owners: list[dict[str, Any]] = []
    for owner_el in root.findall(".//reportingOwner"):
        owner_id = owner_el.find("reportingOwnerId")
        rel = owner_el.find("reportingOwnerRelationship")
        addr = owner_el.find("reportingOwnerAddress")
        owners.append(
            {
                "accession_number": accession_number,
                "owner_cik": _text(owner_id.find("rptOwnerCik"))
                if owner_id is not None
                else None,
                "owner_name": _text(owner_id.find("rptOwnerName"))
                if owner_id is not None
                else None,
                "is_director": _bool_flag(rel.find("isDirector"))
                if rel is not None
                else 0,
                "is_officer": _bool_flag(rel.find("isOfficer"))
                if rel is not None
                else 0,
                "is_ten_pct_owner": _bool_flag(rel.find("isTenPercentOwner"))
                if rel is not None
                else 0,
                "is_other": _bool_flag(rel.find("isOther")) if rel is not None else 0,
                "officer_title": _text(rel.find("officerTitle"))
                if rel is not None
                else None,
                "street1": _text(addr.find("rptOwnerStreet1"))
                if addr is not None
                else None,
                "street2": _text(addr.find("rptOwnerStreet2"))
                if addr is not None
                else None,
                "city": _text(addr.find("rptOwnerCity")) if addr is not None else None,
                "state": _text(addr.find("rptOwnerState"))
                if addr is not None
                else None,
                "zip_code": _text(addr.find("rptOwnerZipCode"))
                if addr is not None
                else None,
            }
        )

    # ── non-derivative transactions ───────────────────────────────────
    nonderiv_trans: list[dict[str, Any]] = []
    for idx, tx in enumerate(root.findall(".//nonDerivativeTransaction"), start=1):
        tc = tx.find("transactionCoding")
        ta = tx.find("transactionAmounts")
        po = tx.find("postTransactionAmounts")
        ow = tx.find("ownershipNature")
        nonderiv_trans.append(
            {
                "accession_number": accession_number,
                "transaction_idx": idx,
                "security_title": _text(tx.find("securityTitle/value")),
                "transaction_date": _text(tx.find("transactionDate/value")),
                "deemed_execution_date": _text(tx.find("deemedExecutionDate/value")),
                "transaction_code": _text(tc.find("transactionCode"))
                if tc is not None
                else None,
                "equity_swap_involved": (
                    _bool_flag(tc.find("equitySwapInvolved")) if tc is not None else 0
                ),
                "transaction_shares": _float(ta.find("transactionShares/value"))
                if ta is not None
                else None,
                "transaction_price": _float(ta.find("transactionPricePerShare/value"))
                if ta is not None
                else None,
                "transaction_acquired_disposed": (
                    _text(ta.find("transactionAcquiredDisposedCode/value"))
                    if ta is not None
                    else None
                ),
                "shares_owned_after": _float(
                    po.find("sharesOwnedFollowingTransaction/value")
                )
                if po is not None
                else None,
                "direct_or_indirect": _text(ow.find("directOrIndirectOwnership/value"))
                if ow is not None
                else None,
                "nature_of_ownership": _text(ow.find("natureOfOwnership/value"))
                if ow is not None
                else None,
            }
        )

    # ── non-derivative holdings ───────────────────────────────────────
    nonderiv_hold: list[dict[str, Any]] = []
    for idx, hld in enumerate(root.findall(".//nonDerivativeHolding"), start=1):
        po = hld.find("postTransactionAmounts")
        ow = hld.find("ownershipNature")
        nonderiv_hold.append(
            {
                "accession_number": accession_number,
                "holding_idx": idx,
                "security_title": _text(hld.find("securityTitle/value")),
                "shares_owned": _float(po.find("sharesOwnedFollowingTransaction/value"))
                if po is not None
                else None,
                "direct_or_indirect": _text(ow.find("directOrIndirectOwnership/value"))
                if ow is not None
                else None,
                "nature_of_ownership": _text(ow.find("natureOfOwnership/value"))
                if ow is not None
                else None,
            }
        )

    # ── derivative transactions ───────────────────────────────────────
    deriv_trans: list[dict[str, Any]] = []
    for idx, tx in enumerate(root.findall(".//derivativeTransaction"), start=1):
        tc = tx.find("transactionCoding")
        ta = tx.find("transactionAmounts")
        po = tx.find("postTransactionAmounts")
        ow = tx.find("ownershipNature")
        us = tx.find("underlyingSecurity")
        deriv_trans.append(
            {
                "accession_number": accession_number,
                "transaction_idx": idx,
                "security_title": _text(tx.find("securityTitle/value")),
                "conversion_or_exercise_price": _float(
                    tx.find("conversionOrExercisePrice/value")
                ),
                "transaction_date": _text(tx.find("transactionDate/value")),
                "deemed_execution_date": _text(tx.find("deemedExecutionDate/value")),
                "transaction_code": _text(tc.find("transactionCode"))
                if tc is not None
                else None,
                "equity_swap_involved": (
                    _bool_flag(tc.find("equitySwapInvolved")) if tc is not None else 0
                ),
                "transaction_shares": _float(ta.find("transactionShares/value"))
                if ta is not None
                else None,
                "transaction_price": _float(ta.find("transactionPricePerShare/value"))
                if ta is not None
                else None,
                "transaction_acquired_disposed": (
                    _text(ta.find("transactionAcquiredDisposedCode/value"))
                    if ta is not None
                    else None
                ),
                "exercise_date": _text(tx.find("exerciseDate/value")),
                "expiration_date": _text(tx.find("expirationDate/value")),
                "underlying_security_title": _text(
                    us.find("underlyingSecurityTitle/value")
                )
                if us is not None
                else None,
                "underlying_security_shares": _float(
                    us.find("underlyingSecurityShares/value")
                )
                if us is not None
                else None,
                "shares_owned_after": _float(
                    po.find("sharesOwnedFollowingTransaction/value")
                )
                if po is not None
                else None,
                "direct_or_indirect": _text(ow.find("directOrIndirectOwnership/value"))
                if ow is not None
                else None,
                "nature_of_ownership": _text(ow.find("natureOfOwnership/value"))
                if ow is not None
                else None,
            }
        )

    # ── derivative holdings ───────────────────────────────────────────
    deriv_hold: list[dict[str, Any]] = []
    for idx, hld in enumerate(root.findall(".//derivativeHolding"), start=1):
        po = hld.find("postTransactionAmounts")
        ow = hld.find("ownershipNature")
        us = hld.find("underlyingSecurity")
        deriv_hold.append(
            {
                "accession_number": accession_number,
                "holding_idx": idx,
                "security_title": _text(hld.find("securityTitle/value")),
                "conversion_or_exercise_price": _float(
                    hld.find("conversionOrExercisePrice/value")
                ),
                "exercise_date": _text(hld.find("exerciseDate/value")),
                "expiration_date": _text(hld.find("expirationDate/value")),
                "underlying_security_title": _text(
                    us.find("underlyingSecurityTitle/value")
                )
                if us is not None
                else None,
                "underlying_security_shares": _float(
                    us.find("underlyingSecurityShares/value")
                )
                if us is not None
                else None,
                "shares_owned": _float(po.find("sharesOwnedFollowingTransaction/value"))
                if po is not None
                else None,
                "direct_or_indirect": _text(ow.find("directOrIndirectOwnership/value"))
                if ow is not None
                else None,
                "nature_of_ownership": _text(ow.find("natureOfOwnership/value"))
                if ow is not None
                else None,
            }
        )

    return {
        "submission": submission,
        "owners": owners,
        "nonderiv_transactions": nonderiv_trans,
        "nonderiv_holdings": nonderiv_hold,
        "deriv_transactions": deriv_trans,
        "deriv_holdings": deriv_hold,
    }


# ── Form 13D / 13G (beneficial ownership) ───────────────────────────────

# EDGAR daily-index files use the full "SCHEDULE 13D/G" spelling while the
# SGML <TYPE> tag inside the filing can use either spelling.  Both are matched
# and then normalised to the abbreviated "SC 13D/G" form so that downstream
# SQL filters (which use the short form) continue to work unchanged.
_SCHEDULE_FORM_RE = re.compile(
    r"<TYPE>((?:SC |SCHEDULE )13[DG](?:/A)?)", re.IGNORECASE
)
_FORM_TYPE_NORMALISE = {
    "SCHEDULE 13D":   "SC 13D",
    "SCHEDULE 13D/A": "SC 13D/A",
    "SCHEDULE 13G":   "SC 13G",
    "SCHEDULE 13G/A": "SC 13G/A",
}

# Header patterns for SC 13D/13G filings.
#
# EDGAR produces two SGML formats depending on the era/system:
#   Old (SGML-tag):  <CIK>0000055555  /  <CONFORMED-NAME>Acme  /  <FILED>20250220
#   New (text-key):  CENTRAL INDEX KEY: 0001275158  /
#                    COMPANY CONFORMED NAME: Acme Corp  /
#                    FILED AS OF DATE: 20260224
#
# Each pattern accepts both variants so that real-world filings are parsed
# correctly.  issuer_ticker is intentionally absent: the EDGAR SGML header
# does not include a <TICKER> field for subject companies; tickers are
# recovered via a CIK join against insider_submissions in the signals layer.
_HEADER_PATTERNS = {
    # Filer CIK: match from the "FILER:" or "FILED BY:" section header
    "filer_cik": re.compile(
        r"(?:^FILER\b|FILED BY\b).*?(?:<CIK>|CENTRAL INDEX KEY:\s*)(\d+)",
        re.IGNORECASE | re.DOTALL | re.MULTILINE,
    ),
    # Filer name: same section — stop at end of line (no DOTALL on capture)
    "filer_name": re.compile(
        r"(?:^FILER\b|FILED BY\b).*?(?:<CONFORMED-NAME>|COMPANY CONFORMED NAME:\s*)([^\n\r]+)",
        re.IGNORECASE | re.DOTALL | re.MULTILINE,
    ),
    # Filing date: <FILED>YYYYMMDD  OR  FILED AS OF DATE: YYYYMMDD
    "filing_date": re.compile(
        r"(?:<FILED>|FILED AS OF DATE:\s*)(\d{8})",
        re.IGNORECASE,
    ),
    # Issuer CIK: within the SUBJECT COMPANY block
    "issuer_cik": re.compile(
        r"SUBJECT COMPANY.*?(?:<CIK>|CENTRAL INDEX KEY:\s*)(\d+)",
        re.IGNORECASE | re.DOTALL,
    ),
    # Issuer name: within the SUBJECT COMPANY block — stop at end of line
    "issuer_name": re.compile(
        r"SUBJECT COMPANY.*?(?:<CONFORMED-NAME>|COMPANY CONFORMED NAME:\s*)([^\n\r]+)",
        re.IGNORECASE | re.DOTALL,
    ),
}

_PERCENT_PATTERN = re.compile(
    r"(?:percent|percentage)\s*(?:of\s*class)?\s*[:\-]?\s*([\d.]+)\s*%?",
    re.IGNORECASE,
)
_SHARES_PATTERN = re.compile(
    r"(?:aggregate\s+amount|number\s+of\s+shares|amount\s+beneficially\s+owned)\s*[:\-]?\s*([\d,]+)",
    re.IGNORECASE,
)


def parse_13d_13g(raw_text: str, accession_number: str) -> dict[str, Any] | None:
    """Best-effort parse of a 13D/13G filing into a beneficial-ownership dict."""
    result: dict[str, Any] = {
        "accession_number": accession_number,
        "filing_date": None,
        "form_type": None,
        "filer_cik": None,
        "filer_name": None,
        "issuer_cik": None,
        "issuer_name": None,
        "issuer_ticker": None,
        "date_of_event": None,
        "shares_beneficially_owned": None,
        "percent_of_class": None,
        "ingest_source": "EDGAR_DAILY",
        "region": "US",
    }

    # Extract and normalise form type (handles both "SC 13D" and "SCHEDULE 13D")
    m = _SCHEDULE_FORM_RE.search(raw_text)
    if m:
        raw_form = m.group(1).strip().upper()
        result["form_type"] = _FORM_TYPE_NORMALISE.get(raw_form, raw_form)

    for key, pattern in _HEADER_PATTERNS.items():
        m = pattern.search(raw_text)
        if m:
            val = m.group(1).strip()
            if key == "filing_date" and len(val) == 8:
                val = f"{val[:4]}-{val[4:6]}-{val[6:8]}"
            result[key] = val

    # Try to find percent of class
    m = _PERCENT_PATTERN.search(raw_text)
    if m:
        try:
            result["percent_of_class"] = float(m.group(1))
        except ValueError:
            pass

    # Try to find aggregate shares
    m = _SHARES_PATTERN.search(raw_text)
    if m:
        try:
            result["shares_beneficially_owned"] = float(m.group(1).replace(",", ""))
        except ValueError:
            pass

    if result["form_type"] is None:
        logger.debug(
            "Could not determine form type for %s — skipping", accession_number
        )
        return None

    return result
