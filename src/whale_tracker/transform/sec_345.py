"""Parse SEC Form 345 quarterly bulk ZIP into canonical structures.

Each ZIP contains tab-separated files: SUBMISSION.tsv, REPORTINGOWNER.tsv,
NONDERIV_TRANS.tsv, NONDERIV_HOLDING.tsv, DERIV_TRANS.tsv, DERIV_HOLDING.tsv,
FOOTNOTES.tsv, OWNER_SIGNATURE.tsv.
"""

import csv
import io
import logging
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

TABLE_NAMES = [
    "SUBMISSION",
    "REPORTINGOWNER",
    "NONDERIV_TRANS",
    "NONDERIV_HOLDING",
    "DERIV_TRANS",
    "DERIV_HOLDING",
]


def _find_file_in_zip(zf: zipfile.ZipFile, prefix: str) -> str | None:
    """Return the first member whose name starts with *prefix* (case-insensitive)."""
    for name in zf.namelist():
        if name.upper().startswith(prefix):
            return name
    return None


def _read_tsv(zf: zipfile.ZipFile, member: str) -> list[dict[str, str]]:
    """Read a TSV member from the ZIP and return a list of row dicts."""
    with zf.open(member) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
        reader = csv.DictReader(text, delimiter="\t")
        return list(reader)


def _safe_float(value: str | None) -> float | None:
    if not value or value.strip() == "":
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None


def _safe_int(value: str | None) -> int | None:
    if not value or value.strip() == "":
        return None
    try:
        return int(float(value.strip()))
    except ValueError:
        return None


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip()
    return v if v else None


# The SEC 345 quarterly bulk data uses "DD-MON-YYYY" dates (e.g. "31-OCT-2025").
# Convert to ISO "YYYY-MM-DD" for storage.
def _iso_date(value: str | None) -> str | None:
    raw = _clean(value)
    if not raw:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw  # store as-is if no format matched


def _parse_relationship(rel: str | None) -> tuple[int, int, int, int]:
    """Parse RPTOWNER_RELATIONSHIP into (is_director, is_officer, is_ten_pct, is_other)."""
    if not rel:
        return 0, 0, 0, 0
    rel_upper = rel.upper()
    return (
        1 if "DIRECTOR" in rel_upper else 0,
        1 if "OFFICER" in rel_upper else 0,
        1 if "10%" in rel_upper else 0,
        1 if "OTHER" in rel_upper else 0,
    )


# ---------------------------------------------------------------------------
# Mapping functions:  raw TSV row → canonical dict matching schema.sql tables
#
# The SEC DERA Form 345 bulk format uses these column names (confirmed 2025-Q4):
#   SUBMISSION:       DOCUMENT_TYPE, ISSUERCIK, ISSUERNAME, ISSUERTRADINGSYMBOL,
#                     DATE_OF_ORIG_SUB, NOT_SUBJECT_SEC16
#   REPORTINGOWNER:   RPTOWNERCIK, RPTOWNERNAME, RPTOWNER_RELATIONSHIP,
#                     RPTOWNER_TITLE, RPTOWNER_STREET1/2, RPTOWNER_CITY,
#                     RPTOWNER_STATE, RPTOWNER_ZIPCODE
#   DERIV_TRANS:      UNDLYNG_SEC_TITLE, UNDLYNG_SEC_SHARES, EXCERCISE_DATE (sic)
#   DERIV_HOLDING:    same underlying renames as DERIV_TRANS
# ---------------------------------------------------------------------------


def _map_submission(row: dict[str, str]) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "filing_date": _iso_date(row.get("FILING_DATE")),
        "form_type": _clean(row.get("DOCUMENT_TYPE")),
        "issuer_cik": _clean(row.get("ISSUERCIK")),
        "issuer_name": _clean(row.get("ISSUERNAME")),
        "issuer_ticker": _clean(row.get("ISSUERTRADINGSYMBOL")),
        "period_of_report": _iso_date(row.get("PERIOD_OF_REPORT")),
        "date_of_original": _iso_date(row.get("DATE_OF_ORIG_SUB")),
        "no_securities_owned": _safe_int(row.get("NO_SECURITIES_OWNED")),
        "not_subject_to_section_16": _safe_int(row.get("NOT_SUBJECT_SEC16")),
        "ingest_source": "BULK_345",
        "region": "US",
    }


def _map_reporting_owner(row: dict[str, str]) -> dict[str, Any]:
    is_dir, is_off, is_10pct, is_other = _parse_relationship(
        row.get("RPTOWNER_RELATIONSHIP")
    )
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "owner_cik": _clean(row.get("RPTOWNERCIK")),
        "owner_name": _clean(row.get("RPTOWNERNAME")),
        "is_director": is_dir,
        "is_officer": is_off,
        "is_ten_pct_owner": is_10pct,
        "is_other": is_other,
        "officer_title": _clean(row.get("RPTOWNER_TITLE")),
        "street1": _clean(row.get("RPTOWNER_STREET1")),
        "street2": _clean(row.get("RPTOWNER_STREET2")),
        "city": _clean(row.get("RPTOWNER_CITY")),
        "state": _clean(row.get("RPTOWNER_STATE")),
        "zip_code": _clean(row.get("RPTOWNER_ZIPCODE")),
    }


def _map_nonderiv_trans(row: dict[str, str], idx: int) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "transaction_idx": idx,
        "security_title": _clean(row.get("SECURITY_TITLE")),
        "transaction_date": _iso_date(row.get("TRANS_DATE")),
        "deemed_execution_date": _iso_date(row.get("DEEMED_EXECUTION_DATE")),
        "transaction_code": _clean(row.get("TRANS_CODE")),
        "equity_swap_involved": _safe_int(row.get("EQUITY_SWAP_INVOLVED")),
        "transaction_shares": _safe_float(row.get("TRANS_SHARES")),
        "transaction_price": _safe_float(row.get("TRANS_PRICEPERSHARE")),
        "transaction_acquired_disposed": _clean(row.get("TRANS_ACQUIRED_DISP_CD")),
        "shares_owned_after": _safe_float(row.get("SHRS_OWND_FOLWNG_TRANS")),
        "direct_or_indirect": _clean(row.get("DIRECT_INDIRECT_OWNERSHIP")),
        "nature_of_ownership": _clean(row.get("NATURE_OF_OWNERSHIP")),
    }


def _map_nonderiv_holding(row: dict[str, str], idx: int) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "holding_idx": idx,
        "security_title": _clean(row.get("SECURITY_TITLE")),
        "shares_owned": _safe_float(row.get("SHRS_OWND_FOLWNG_TRANS")),
        "direct_or_indirect": _clean(row.get("DIRECT_INDIRECT_OWNERSHIP")),
        "nature_of_ownership": _clean(row.get("NATURE_OF_OWNERSHIP")),
    }


def _map_deriv_trans(row: dict[str, str], idx: int) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "transaction_idx": idx,
        "security_title": _clean(row.get("SECURITY_TITLE")),
        "conversion_or_exercise_price": _safe_float(row.get("CONV_EXERCISE_PRICE")),
        "transaction_date": _iso_date(row.get("TRANS_DATE")),
        "deemed_execution_date": _iso_date(row.get("DEEMED_EXECUTION_DATE")),
        "transaction_code": _clean(row.get("TRANS_CODE")),
        "equity_swap_involved": _safe_int(row.get("EQUITY_SWAP_INVOLVED")),
        "transaction_shares": _safe_float(row.get("TRANS_SHARES")),
        "transaction_price": _safe_float(row.get("TRANS_PRICEPERSHARE")),
        "transaction_acquired_disposed": _clean(row.get("TRANS_ACQUIRED_DISP_CD")),
        # TSV has a typo: "EXCERCISE_DATE" (extra C) — handle both spellings
        "exercise_date": _iso_date(
            row.get("EXCERCISE_DATE") or row.get("EXERCISE_DATE")
        ),
        "expiration_date": _iso_date(row.get("EXPIRATION_DATE")),
        "underlying_security_title": _clean(row.get("UNDLYNG_SEC_TITLE")),
        "underlying_security_shares": _safe_float(row.get("UNDLYNG_SEC_SHARES")),
        "shares_owned_after": _safe_float(row.get("SHRS_OWND_FOLWNG_TRANS")),
        "direct_or_indirect": _clean(row.get("DIRECT_INDIRECT_OWNERSHIP")),
        "nature_of_ownership": _clean(row.get("NATURE_OF_OWNERSHIP")),
    }


def _map_deriv_holding(row: dict[str, str], idx: int) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "holding_idx": idx,
        "security_title": _clean(row.get("SECURITY_TITLE")),
        "conversion_or_exercise_price": _safe_float(row.get("CONV_EXERCISE_PRICE")),
        # same EXCERCISE_DATE typo as in DERIV_TRANS
        "exercise_date": _iso_date(
            row.get("EXCERCISE_DATE") or row.get("EXERCISE_DATE")
        ),
        "expiration_date": _iso_date(row.get("EXPIRATION_DATE")),
        "underlying_security_title": _clean(row.get("UNDLYNG_SEC_TITLE")),
        "underlying_security_shares": _safe_float(row.get("UNDLYNG_SEC_SHARES")),
        "shares_owned": _safe_float(row.get("SHRS_OWND_FOLWNG_TRANS")),
        "direct_or_indirect": _clean(row.get("DIRECT_INDIRECT_OWNERSHIP")),
        "nature_of_ownership": _clean(row.get("NATURE_OF_OWNERSHIP")),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


class Form345Data:
    """Container for parsed Form 345 data from one quarterly ZIP."""

    __slots__ = (
        "submissions",
        "reporting_owners",
        "nonderiv_transactions",
        "nonderiv_holdings",
        "deriv_transactions",
        "deriv_holdings",
    )

    def __init__(self) -> None:
        self.submissions: list[dict[str, Any]] = []
        self.reporting_owners: list[dict[str, Any]] = []
        self.nonderiv_transactions: list[dict[str, Any]] = []
        self.nonderiv_holdings: list[dict[str, Any]] = []
        self.deriv_transactions: list[dict[str, Any]] = []
        self.deriv_holdings: list[dict[str, Any]] = []


def parse_345_zip(zip_path: Path) -> Form345Data:
    """Parse a quarterly Form 345 ZIP and return canonical structures."""
    data = Form345Data()

    with zipfile.ZipFile(zip_path, "r") as zf:
        # Submissions
        member = _find_file_in_zip(zf, "SUBMISSION")
        if member:
            rows = _read_tsv(zf, member)
            for row in rows:
                try:
                    data.submissions.append(_map_submission(row))
                except Exception:
                    logger.debug("Bad SUBMISSION row: %s", row, exc_info=True)
            logger.info(
                "Parsed %d submissions from %s", len(data.submissions), zip_path.name
            )

        # Reporting owners
        member = _find_file_in_zip(zf, "REPORTINGOWNER")
        if member:
            rows = _read_tsv(zf, member)
            for row in rows:
                try:
                    data.reporting_owners.append(_map_reporting_owner(row))
                except Exception:
                    logger.debug("Bad REPORTINGOWNER row: %s", row, exc_info=True)
            logger.info("Parsed %d reporting owners", len(data.reporting_owners))

        # Non-derivative transactions
        member = _find_file_in_zip(zf, "NONDERIV_TRANS")
        if member:
            rows = _read_tsv(zf, member)
            accession_counter: dict[str, int] = {}
            for row in rows:
                try:
                    acc = row.get("ACCESSION_NUMBER", "")
                    accession_counter[acc] = accession_counter.get(acc, 0) + 1
                    data.nonderiv_transactions.append(
                        _map_nonderiv_trans(row, accession_counter[acc])
                    )
                except Exception:
                    logger.debug("Bad NONDERIV_TRANS row: %s", row, exc_info=True)
            logger.info(
                "Parsed %d non-deriv transactions", len(data.nonderiv_transactions)
            )

        # Non-derivative holdings
        member = _find_file_in_zip(zf, "NONDERIV_HOLDING")
        if member:
            rows = _read_tsv(zf, member)
            accession_counter = {}
            for row in rows:
                try:
                    acc = row.get("ACCESSION_NUMBER", "")
                    accession_counter[acc] = accession_counter.get(acc, 0) + 1
                    data.nonderiv_holdings.append(
                        _map_nonderiv_holding(row, accession_counter[acc])
                    )
                except Exception:
                    logger.debug("Bad NONDERIV_HOLDING row: %s", row, exc_info=True)
            logger.info("Parsed %d non-deriv holdings", len(data.nonderiv_holdings))

        # Derivative transactions
        member = _find_file_in_zip(zf, "DERIV_TRANS")
        if member:
            rows = _read_tsv(zf, member)
            accession_counter = {}
            for row in rows:
                try:
                    acc = row.get("ACCESSION_NUMBER", "")
                    accession_counter[acc] = accession_counter.get(acc, 0) + 1
                    data.deriv_transactions.append(
                        _map_deriv_trans(row, accession_counter[acc])
                    )
                except Exception:
                    logger.debug("Bad DERIV_TRANS row: %s", row, exc_info=True)
            logger.info("Parsed %d deriv transactions", len(data.deriv_transactions))

        # Derivative holdings
        member = _find_file_in_zip(zf, "DERIV_HOLDING")
        if member:
            rows = _read_tsv(zf, member)
            accession_counter = {}
            for row in rows:
                try:
                    acc = row.get("ACCESSION_NUMBER", "")
                    accession_counter[acc] = accession_counter.get(acc, 0) + 1
                    data.deriv_holdings.append(
                        _map_deriv_holding(row, accession_counter[acc])
                    )
                except Exception:
                    logger.debug("Bad DERIV_HOLDING row: %s", row, exc_info=True)
            logger.info("Parsed %d deriv holdings", len(data.deriv_holdings))

    return data
