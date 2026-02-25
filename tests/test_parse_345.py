"""Tests for Form 345 quarterly bulk parser."""

import zipfile
from pathlib import Path

from whale_tracker.transform.sec_345 import Form345Data, parse_345_zip

SUBMISSION_HEADER = (
    "ACCESSION_NUMBER\tFILING_DATE\tFORM_TYPE\tISSUER_CIK\tISSUER_NAME\t"
    "ISSUER_TRADING_SYMBOL\tPERIOD_OF_REPORT\tDATE_OF_ORIGINAL_SUBMISSION\t"
    "NO_SECURITIES_OWNED\tNOT_SUBJECT_TO_SECTION_16"
)
SUBMISSION_ROW = (
    "0001234567-25-000001\t2025-01-15\t4\t12345\tAcme Corp\tACME\t2025-01-14\t\t0\t0"
)

REPORTING_OWNER_HEADER = (
    "ACCESSION_NUMBER\tOWNER_CIK\tOWNER_NAME\tIS_DIRECTOR\tIS_OFFICER\t"
    "IS_TEN_PERCENT_OWNER\tIS_OTHER\tOFFICER_TITLE\tSTREET1\tSTREET2\tCITY\tSTATE\tZIP"
)
REPORTING_OWNER_ROW = "0001234567-25-000001\t99999\tJohn Doe\t1\t1\t0\t0\tCEO\t123 Main\t\tNew York\tNY\t10001"

NONDERIV_TRANS_HEADER = (
    "ACCESSION_NUMBER\tSECURITY_TITLE\tTRANS_DATE\tDEEMED_EXECUTION_DATE\t"
    "TRANS_CODE\tEQUITY_SWAP_INVOLVED\tTRANS_SHARES\tTRANS_PRICEPERSHARE\t"
    "TRANS_ACQUIRED_DISP_CD\tSHRS_OWND_FOLWNG_TRANS\tDIRECT_INDIRECT_OWNERSHIP\t"
    "NATURE_OF_OWNERSHIP"
)
NONDERIV_TRANS_ROW = "0001234567-25-000001\tCommon Stock\t2025-01-14\t\tP\t0\t10000\t25.50\tA\t50000\tD\t"


def _make_345_zip(tmp_path: Path) -> Path:
    """Create a minimal Form 345 ZIP fixture."""
    zip_path = tmp_path / "test_form345.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("SUBMISSION.tsv", f"{SUBMISSION_HEADER}\n{SUBMISSION_ROW}\n")
        zf.writestr(
            "REPORTINGOWNER.tsv", f"{REPORTING_OWNER_HEADER}\n{REPORTING_OWNER_ROW}\n"
        )
        zf.writestr(
            "NONDERIV_TRANS.tsv", f"{NONDERIV_TRANS_HEADER}\n{NONDERIV_TRANS_ROW}\n"
        )
    return zip_path


def test_parse_345_submissions(tmp_path: Path) -> None:
    zip_path = _make_345_zip(tmp_path)
    data = parse_345_zip(zip_path)

    assert isinstance(data, Form345Data)
    assert len(data.submissions) == 1
    sub = data.submissions[0]
    assert sub["accession_number"] == "0001234567-25-000001"
    assert sub["form_type"] == "4"
    assert sub["issuer_cik"] == "12345"
    assert sub["issuer_ticker"] == "ACME"
    assert sub["ingest_source"] == "BULK_345"


def test_parse_345_reporting_owners(tmp_path: Path) -> None:
    zip_path = _make_345_zip(tmp_path)
    data = parse_345_zip(zip_path)

    assert len(data.reporting_owners) == 1
    owner = data.reporting_owners[0]
    assert owner["owner_cik"] == "99999"
    assert owner["owner_name"] == "John Doe"
    assert owner["is_director"] == 1
    assert owner["officer_title"] == "CEO"


def test_parse_345_nonderiv_transactions(tmp_path: Path) -> None:
    zip_path = _make_345_zip(tmp_path)
    data = parse_345_zip(zip_path)

    assert len(data.nonderiv_transactions) == 1
    tx = data.nonderiv_transactions[0]
    assert tx["transaction_code"] == "P"
    assert tx["transaction_shares"] == 10000.0
    assert tx["transaction_price"] == 25.50
    assert tx["transaction_acquired_disposed"] == "A"
    assert tx["shares_owned_after"] == 50000.0


def test_parse_345_empty_zip(tmp_path: Path) -> None:
    zip_path = tmp_path / "empty.zip"
    with zipfile.ZipFile(zip_path, "w"):
        pass  # empty ZIP
    data = parse_345_zip(zip_path)
    assert len(data.submissions) == 0
