"""Parse SEC Form 13F quarterly bulk ZIP into canonical structures.

Each ZIP contains tab-separated files: COVERPAGE.tsv and INFOTABLE.tsv.
"""

import csv
import io
import logging
import zipfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _find_file_in_zip(zf: zipfile.ZipFile, prefix: str) -> str | None:
    for name in zf.namelist():
        if name.upper().startswith(prefix):
            return name
    return None


def _read_tsv(zf: zipfile.ZipFile, member: str) -> list[dict[str, str]]:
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


# ---------------------------------------------------------------------------
# Mapping functions
# ---------------------------------------------------------------------------


def _map_coverpage(row: dict[str, str]) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "filing_date": _clean(row.get("FILING_DATE")),
        "form_type": _clean(row.get("FORM_TYPE")),
        "manager_cik": _clean(row.get("CIK")),
        "manager_name": _clean(row.get("FILING_MANAGER_NAME")),
        "period_of_report": _clean(row.get("PERIOD_OF_REPORT")),
        "report_type": _clean(row.get("REPORT_TYPE")),
        "other_managers_count": _safe_int(row.get("OTHER_MANAGERS_COUNT")),
        "table_entry_total": _safe_int(row.get("TABLE_ENTRY_TOTAL")),
        "table_value_total": _safe_float(row.get("TABLE_VALUE_TOTAL")),
        "ingest_source": "BULK_13F",
        "region": "US",
    }


def _map_infotable(row: dict[str, str], idx: int) -> dict[str, Any]:
    return {
        "accession_number": _clean(row.get("ACCESSION_NUMBER")),
        "holding_idx": idx,
        "issuer_name": _clean(row.get("NAMEOFISSUER")),
        "title_of_class": _clean(row.get("TITLEOFCLASS")),
        "cusip": _clean(row.get("CUSIP")),
        "figi": _clean(row.get("FIGI")),
        "value_x1000": _safe_float(row.get("VALUE")),
        "shares_or_principal": _safe_float(row.get("SSHPRNAMT")),
        "shares_or_principal_type": _clean(row.get("SSHPRNAMTTYPE")),
        "put_call": _clean(row.get("PUTCALL")),
        "investment_discretion": _clean(row.get("INVESTMENTDISCRETION")),
        "voting_authority_sole": _safe_int(row.get("SOLE")),
        "voting_authority_shared": _safe_int(row.get("SHARED")),
        "voting_authority_none": _safe_int(row.get("NONE")),
        "other_manager": _clean(row.get("OTHERMANAGER")),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


class Form13FData:
    """Container for parsed Form 13F data from one quarterly ZIP."""

    __slots__ = ("filings", "holdings")

    def __init__(self) -> None:
        self.filings: list[dict[str, Any]] = []
        self.holdings: list[dict[str, Any]] = []


def parse_13f_zip(zip_path: Path) -> Form13FData:
    """Parse a quarterly Form 13F ZIP and return canonical structures."""
    data = Form13FData()

    with zipfile.ZipFile(zip_path, "r") as zf:
        # Cover pages → institutional_filings
        member = _find_file_in_zip(zf, "COVERPAGE")
        if member:
            rows = _read_tsv(zf, member)
            for row in rows:
                try:
                    data.filings.append(_map_coverpage(row))
                except Exception:
                    logger.debug("Bad COVERPAGE row: %s", row, exc_info=True)
            logger.info(
                "Parsed %d 13F filings from %s", len(data.filings), zip_path.name
            )

        # Info tables → institutional_holdings
        member = _find_file_in_zip(zf, "INFOTABLE")
        if member:
            rows = _read_tsv(zf, member)
            accession_counter: dict[str, int] = {}
            for row in rows:
                try:
                    acc = row.get("ACCESSION_NUMBER", "")
                    accession_counter[acc] = accession_counter.get(acc, 0) + 1
                    data.holdings.append(_map_infotable(row, accession_counter[acc]))
                except Exception:
                    logger.debug("Bad INFOTABLE row: %s", row, exc_info=True)
            logger.info("Parsed %d 13F holdings", len(data.holdings))

    return data
